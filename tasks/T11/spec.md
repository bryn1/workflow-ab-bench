# T11 — Ärenden (case tracker with a pinned forward-only status machine)

Task spec for the BRF Syrsan admin app (FastAPI + stdlib sqlite3 backend in `app/`, vanilla
ES-module SPA in `web/`, pytest suite in `tests/`). Authored against the read-only clone at
HEAD `9a9402f`. This ticket EXTENDS the existing app: everything that exists today (units,
members, rights, transactions CRUD, bulk-avgift, CSV import, kalkyl, granskning, redovisning,
the hash-router nav, the door-gate, the demo write-guard, the seed) is NOT re-specified here
and stays byte-identical. This file pins the product contract: API shapes, statuses, Swedish
error strings and UI copy are binding; internal storage design is the builder's choice beyond
the DDL pinned below. Length note: a task spec enumerates its whole acceptance contract, so
it exceeds the 150-line report norm. The board's product-level answers live in
`clarifications.md` beside this file.

## User story

Som styrelseledamot i BRF Syrsan vill jag logga fel, anmälningar och önskemål i ett enda
ärendeläge i stället för i whatsapp-trådar. Jag skapar ett ärende med en rubrik, vad det
gäller (typ), vem som ansvarar och eventuellt en förfallodag; jag ser vilka ärenden som är
förfallna per ett valt datum; och jag flyttar ärendet genom statusarna
öppen → under-arbete → åtgärdat → avslutad. Bakåt går det aldrig: ett avslutat ärende är
avslutat, och ett ärende som inte är avslutat kan inte raderas — historien får inte kunna
försvinna halvfärdig.

## Boot contract (uvicorn idiom, same posture as T03/T04)

- Pytest level: `fastapi.testclient.TestClient` on `app.main:app`, isolated `BOSTADSRATT_DB`
  scratch file (the existing `tests/test_api.py` posture). `python -m pytest tests/ -q` green.
- Live-server level: server entry `python app/server.py` run from the repo root, binding
  `0.0.0.0:$PORT` (env `PORT`, clone default 8651) on loopback under the harness; DB file via
  env `BOSTADSRATT_DB`; `PUBLISH_MODE` unset. The harness runs the server with
  `SYRSAN_DOOR_TOKEN` set (door ARMED) and every client request carries cookie `syrsan_door`
  — arming the door is what skips the `DemoWriteGuard` 10-writes/300 s token bucket that would
  otherwise false-red per-test `POST /api/seed/reset` calls (the app's own `tests/conftest.py`
  collection posture). With `PUBLISH_MODE` unset, `POST /api/seed/reset` answers `200`.
- The new `/api/arenden*` routes inherit door-gate and demo-write-guard exactly like every
  existing route (wired centrally in `app/main.py`); no route-local auth or throttle logic.

## Functional requirements

### FR-1 — Two new tables (DDL pinned), seed untouched
The feature owns two tables. Identifiers are ascii-Swedish (diacritics stripped) exactly as
every existing identifier in `app/db.py` (`vaning`, `upplatelsetyp`, `ovriga_intakter`); the
enum VALUES below are Swedish words and are pinned byte-exact, including å/ä/ö.

```sql
CREATE TABLE IF NOT EXISTS arenden (
  id INTEGER PRIMARY KEY,
  rubrik TEXT NOT NULL,
  beskrivning TEXT,
  typ TEXT NOT NULL CHECK (typ IN ('fel','anmälning','önskemål')),
  status TEXT NOT NULL DEFAULT 'öppen'
    CHECK (status IN ('öppen','under-arbete','åtgärdat','avslutad')),
  ansvarig TEXT,
  enhet TEXT,
  prioritet TEXT NOT NULL DEFAULT 'normal' CHECK (prioritet IN ('låg','normal','hög')),
  forefallodatum TEXT
);
CREATE TABLE IF NOT EXISTS arende_transitions (
  id INTEGER PRIMARY KEY,
  arende_id INTEGER NOT NULL REFERENCES arenden(id),
  datum TEXT NOT NULL,
  fran TEXT NOT NULL,
  till TEXT NOT NULL,
  av TEXT NOT NULL
);
```

Neither FK uses `ON DELETE CASCADE` (the app's existing discipline — see T04-style rule in
Non-goals; cleanup is FR-7's observable deletion rule, not a cascade). `ansvarig` and `enhet`
are plain TEXT: write-time validated reference strings (FR-3), never foreign keys — they must
NEVER enter the existing member/unit DELETE 409 reference checks. The existing demo seed
gains NO rows: on a fresh seed both tables are empty. JSON row objects are `SELECT *`
passthroughs, so every `ärende`'s keys are exactly the column names:
`id, rubrik, beskrivning, typ, status, ansvarig, enhet, prioritet, forefallodatum`.

### FR-2 — POST /api/arenden (create)
Body: `rubrik` (required, non-empty string), `beskrivning` (optional, default null), `typ`
(required, exactly `"fel"`, `"anmälning"` or `"önskemål"`), `prioritet` (optional, exactly
`"låg"`, `"normal"` or `"hög"`, default `"normal"`), `forefallodatum` (optional, strict ISO
date), `ansvarig` (optional, see FR-3), `enhet` (optional, see FR-3). A `status` key — or any
unknown key — in the create body is ignored (pydantic default); a new ärende is ALWAYS
`status: "öppen"`.

Success → `201` with the full detail object (FR-6 shape): the created row and
`"transitions": []` (the first transition row exists only after FR-5's endpoint has run).

Status codes, exhaustive:

| Condition | Code / body |
|---|---|
| created | `201`, detail object (row + `"transitions": []`) |
| missing `rubrik`/`typ`; `rubrik` `""`; `typ` or `prioritet` outside its enum; `forefallodatum` not a strict ISO date; `av`-type shape errors anywhere | `422` — body-shape violations answered by pydantic's default `{"detail": [...]}` list, exactly as today for e.g. `POST /api/transactions` with `belopp <= 0`; only the validator message below is byte-pinned |
| malformed `forefallodatum` (validator) | `422`, detail list whose `msg` string is exactly `"forefallodatum måste vara ett giltigt ISO-datum (YYYY-MM-DD)"` (mirrors the `r_tx.py` `datum` validator wording) |
| `ansvarig` names no member (checked first) | `404`, `{"detail": "medlem <ansvarig> finns inte"}` with the submitted value echoed after `.strip()`, byte-exact |
| `enhet` matches no unit (checked second) | `404`, `{"detail": "enhet <enhet> finns inte"}` — the byte-exact existing string from `app/r_import.py`'s row-skip reason |
| both unknown | the `ansvarig` 404 wins (check order pinned) |

`forefallodatum` strictness mirrors `r_tx.is_valid_iso_date`: shape `YYYY-MM-DD` AND a real
calendar date (`2026-13-45` → 422). Error bodies keep the app's pinned `{"detail": ...}`
shape.

### FR-3 — Reference strings: `ansvarig` and `enhet` (name-match contract, mirrored)
Both are matched at write time with the app's ONE existing by-name contract — the CSV import
lookup in `app/r_import.py`: value `.strip()`ed, compared as an EXACT, case-sensitive string.
- `enhet`: must equal some `units.beteckning` (`"1/1"` … `"6/6"`). The stored value is the
  stripped string; GET returns it verbatim.
- `ansvarig`: must equal a member's full name `fornamn + " " + efternamn` (exactly one space;
  e.g. `"Anna Lindqvist"`). The stored value is the stripped string; GET returns it verbatim.
The strings are frozen at write time: a later member rename or unit re-designation never
rewrites existing ärenden, and there is no edit route (Non-goals) — see clarifications Q2.

### FR-4 — GET /api/arenden (list) and GET /api/arenden/förfallna
`GET /api/arenden` → `200 {"items": [...]}`, rows in `id` ascending (the app's roster idiom).
Optional query filters `status`, `typ`, `ansvarig`, combined with AND (all three must match);
an absent OR empty-string filter value is ignored (the `if manad:` truthiness idiom in
`r_tx.list_tx`). `status`/`typ` compare exact against the stored enum value; `ansvarig`
compares by EXACT equality against the stored string (no strip, no case fold — the
`rikting`/`kategori` passthrough idiom). Collection rows carry EXACTLY the nine column keys
of FR-1 — no `transitions` key (clarifications Q3).

| Condition | Code / body |
|---|---|
| no/valid filters | `200 {"items": [...]}` (empty list `[]` is a state, not an error) |
| `status` not one of the four status words | `400`, `{"detail": "okänt status"}` |
| `typ` not one of the three typ words | `400`, `{"detail": "okänd typ"}` (byte-mirrors the existing `"okänd kategori"` wording) |
| `ansvarig` matches nobody | `200 {"items": []}` — a free-text filter is not an existence check |

`GET /api/arenden/förfallna` — the as_of-parameterized overdue view. Optional
`as_of=YYYY-MM-DD` (default: the server's current date). An ärende is förfallen iff ALL of:
`forefallodatum` is not null; `forefallodatum < as_of` compared as ISO date STRINGS —
STRICTLY after the due date, the app's existing date semantics (`app/domain.py` compares ISO
date strings lexicographically, e.g. the `UTSLINGAR_ARETS_SLUT` rule `d >= f"{ar}-12-15"`;
an ärende ON its förfallodatum is therefore NOT yet förfallen — clarifications Q6); and
`status != 'avslutad'` (a closed case stops accruing). Rows in `(forefallodatum, id)`
ascending (the `ORDER BY datum, id` ASC idiom of `GET /api/transactions`).

| Condition | Code / body |
|---|---|
| any `as_of` (including default) | `200 {"items": [...]}`, collection row shape |
| `as_of` not a strict ISO date | `422`, detail list whose `msg` string is exactly `"as_of måste vara ett giltigt ISO-datum (YYYY-MM-DD)"` |

IMPLEMENTATION PIN (contract-visible): the förfallna route MUST be declared before
`/api/arenden/{aid}`, and `aid` MUST stay typed `int` — observable consequence: a GET of the
förfallna path never 422s on its path segment; it answers with the table above.

### FR-5 — POST /api/arenden/{aid}/status (the ONLY way status changes)
Body: `{"till": "<status word>", "av": "<non-empty string>"}`. `till` is validated by pydantic
Literal (unknown value → 422, default detail). `av` is required, `min_length=1` (empty `""` →
422); it is free text stored VERBATIM (not a membership check — clarifications Q8) and is the
`av` of the transition log row.

On success (all conditions below hold): atomically (same commit) the ärende's `status`
becomes `till`, and ONE row is written to `arende_transitions`: `datum` = the server's current
date as `YYYY-MM-DD` (no client override; clarifications Q9), `fran` = the previous status,
`till` = the new status, `av` = the submitted string verbatim. Response `200` with the full
detail object (FR-6) whose `transitions` includes the new row.

| Condition | Code / body |
|---|---|
| legal forward move | `200`, detail object |
| `aid` not an int | `422` (FastAPI path typing, as today) |
| body fails pydantic (missing/unknown `till`, missing/empty `av`) — ANY id, even unknown | `422`, default detail (framework validates body BEFORE the handler runs; clarifications Q4 note) |
| unknown `aid` with a valid body | `404`, `{"detail": "ärende finns inte"}` |
| `till` NOT strictly forward from the current status (backwards, same-status, or ANY move from `avslutad`) | `409`, `{"detail": "status kan bara bytas framåt"}` — byte-pinned, one string for all three cases |

### FR-6 — GET /api/arenden/{aid} (detail)
| Condition | Code / body |
|---|---|
| known int id | `200`: the nine column keys + `"transitions": [...]` — transition log rows `{"id","arende_id","datum","fran","till","av"}` in `id` ascending; `[]` when none (key ALWAYS present, never null — clarifications Q3) |
| id not an int | `422` |
| unknown id | `404`, `{"detail": "ärende finns inte"}` |

### FR-7 — DELETE /api/arenden/{aid}
| Condition | Code / body |
|---|---|
| status is `"avslutad"` | `204`; the ärende row AND its transition rows are gone (observable pin E7: if the id is later reused, the new detail shows `"transitions": []`, never old rows) |
| any other status | `409`, `{"detail": "ärendet kan bara raderas när det är avslutat"}` |
| id not an int | `422` |
| unknown id | `404`, `{"detail": "ärende finns inte"}` |

### FR-8 — The pinned state machine (THE business rule)
Status order (the ranks): `öppen` (1) → `under-arbete` (2) → `åtgärdat` (3) → `avslutad` (4).
A transition is legal **iff `rank(till) > rank(fran)`** — strictly forward. Skips are forward
moves and are legal; the complete legal set is exactly these six arrows:

| from → to | rank move | legal? |
|---|---|---|
| `öppen` → `under-arbete` | 1→2 | YES |
| `öppen` → `åtgärdat` | 1→3 | YES (skip) |
| `öppen` → `avslutad` | 1→4 | YES (skip) |
| `under-arbete` → `åtgärdat` | 2→3 | YES |
| `under-arbete` → `avslutad` | 2→4 | YES (skip) |
| `åtgärdat` → `avslutad` | 3→4 | YES |
| any of the 6 reverse arrows (`under-arbete`→`öppen`, `åtgärdat`→`öppen`, `åtgärdat`→`under-arbete`, `avslutad`→`öppen`, `avslutad`→`under-arbete`, `avslutad`→`åtgärdat`) | — | NO → 409 `"status kan bara bytas framåt"` |
| any of the 4 self arrows (`X`→`X`) | equal | NO → 409, same string |

`avslutad` is TERMINAL: all four arrows out of it are in the illegal rows above (clarifications
Q5: why strict-forward instead of a step-only chain). Only the POST status endpoint moves
status; no other route may ever write the `status` column, and creation always lands `öppen`.

### FR-9 — Worked example (pinned, derive your reading of FR-8 from this)
Fresh seed. `POST /api/arenden {"rubrik":"Fukt i trapphus 2","typ":"fel","enhet":"2/3",
"ansvarig":"Erik Nilsson","prioritet":"hög","forefallodatum":"2026-02-10"}` → `201`,
`status: "öppen"`, `transitions: []`. Now the board fixes it in one go and SKIPS
`under-arbete`: `POST /api/arenden/1/status {"till":"åtgärdat","av":"Erik Nilsson"}` →
**legal, 200**, because rank(åtgärdat)=3 > rank(öppen)=1 and FR-8 allows any strictly-forward
move. Detail now shows `status: "åtgärdat"` and exactly one transition
`{"fran":"öppen","till":"åtgärdat","av":"Erik Nilsson","datum":"<server-date>", ...}`.
Follow-on consequences (all pinned): `POST .../status {"till":"under-arbete",...}` → `409
"status kan bara bytas framåt"` (rank 2 < 3); `DELETE /api/arenden/1` → `409 "ärendet kan
bara raderas när det är avslutat"`; then `POST .../status {"till":"avslutad","av":"Styrelsen"}`
→ `200`; two more transition rows exist (fran/till chain `öppen→åtgärdat→avslutad`); `DELETE
/api/arenden/1` → `204`; `GET /api/arenden/1` → `404 "ärende finns inte"`.

### FR-10 — Persistence and reset hygiene
`arenden` and `arende_transitions` live in the app's existing SQLite database and survive a
server restart (same `BOSTADSRATT_DB` — pytest proxy: a second `TestClient` on the same file).
`POST /api/seed/reset` also deletes all rows of BOTH new tables (its `{"ok": true}` response,
its dev-only role and its 403-under-`PUBLISH_MODE=1` posture are unchanged). After a reset the
tables are empty again — the seed gains no ärende rows.

### FR-11 — New SPA tab "Ärenden"
The hash-router nav gains exactly one tab: label `Ärenden`, hash `arenden`, appended AFTER
`Årsredovisning`; the seven existing tabs keep their exact labels, hashes and order, and
unknown-route behavior (`"Sidan hittades inte"`) is unchanged. Rendering module (ascii
filename rule): `web/js/views/arenden.js`. The view follows DESIGN.md (skeleton while
loading, `.empty-state`, 375px, api.js error-banner discipline — raw JSON is never shown).
Byte-pinned copy inside the module: heading `Ärenden`; empty-state title `Inga ärenden`;
primary button `Skapa ärende`; the transition control (a choice of strictly-later statuses +
button `Uppdatera status`); filter checkbox `Endast förfallna` (checked = GET
`/api/arenden/förfallna`, using the as_of semantics of FR-4); status chips labeled
`Öppen` / `Under arbete` / `Åtgärdat` / `Avslutad` while each row carries `data-status` with
the EXACT API value (`öppen` / `under-arbete` / `åtgärdat` / `avslutad`) — the T04-style
hook. A 409/404/400 from the API surfaces its Swedish message in the standard error banner.

### FR-12 — Docs stay true
`docs/ARCHITECTURE.md` is EXTENDED: a router-module row and the new API rows land in the
pinned API table; no existing documented contract is rewritten (extension is required doc
hygiene; a rewrite of pinned rows is not).

## Non-goals

- No PUT/PATCH/edit route of any kind: ärende fields are frozen at creation; status changes
  ONLY via FR-5. A typo in `rubrik` is corrected by finishing the case (the machine's own
  path), not by editing.
- No second source of the words: the incidental existing UI words `Åtgärder` (table column
  headers), the `api.js` 405 string and CSS comments containing `rubriker`/`åtgärdsknappar`
  stay untouched; `åtgärd` is NOT used as a term of this feature (the status word is
  `åtgärdat`, a distinct word — see Absence-proof).
- No new seed rows and no demo ärenden; the tables start empty by design.
- No users, sessions or auth changes: `av` is free text (FR-5); the door-gate and
  demo write-guard postures are inherited unchanged, no new access layer.
- No changes to any existing endpoint contract: all existing response shapes, status codes
  and Swedish messages stay byte-identical. In particular the member/unit DELETE 409
  reference checks do NOT gain arende conditions — `ansvarig`/`enhet` are strings by
  contract and the transition log references only ärenden.
- No notifications, reminders or e-post for förfallna ärenden; no "förfallen" badge logic
  beyond FR-4's endpoint.
- No reopening path: `avslutad` is terminal (FR-8). No deleting a non-avslutad ärende (FR-7).
- Storage internals beyond the FR-1 DDL and FR-7's observable cleanup are the implementer's
  choice (module name, handler layout), EXCEPT: neither new FK may use `ON DELETE CASCADE`.

## Acceptance surface

HTTP level (pytest + `TestClient` on `app.main:app`, isolated `BOSTADSRATT_DB` per the
existing `tests/test_api.py` posture, fresh seeded DB per scenario; seeded roster gives valid
names `Anna Lindqvist` … `Nils Larsson` and units `1/1` … `6/6`; date pins below use
`as_of`, so no clock patching is needed except where stated):

| # | Scenario | Expected (byte-exact where quoted) |
|---|---|---|
| 1 | Fresh seed: `GET /api/arenden` | `200 {"items": []}` |
| 2 | `POST /api/arenden {"rubrik":"Packat i tvättstuga","typ":"fel"}` | `201`; `status "öppen"`, `prioritet "normal"`, `beskrivning/ansvarig/enhet/forefallodatum` null; `"transitions": []` |
| 3 | Create all-fields (FR-9 example body) | `201`; every field stored verbatim (stripped), `transitions []` |
| 4 | `ansvarig":"Anna Flyttad"` | `404 {"detail":"medlem Anna Flyttad finns inte"}`; `"enhet":"9/9"` → `404 {"detail":"enhet 9/9 finns inte"}`; both unknown together → the `ansvarig` 404 |
| 5 | Shape errors: `typ:"klander"`; `rubrik:""`; missing `typ`; `prioritet:"kritisk"`; `forefallodatum:"2026-13-45"` | each `422`; the date leg's detail `msg` is exactly `"forefallodatum måste vara ett giltigt ISO-datum (YYYY-MM-DD)"` |
| 6 | Legal chain from FR-9 (skip to `åtgärdat`, then `avslutad`) | each `200`; after first transition `transitions` has one row `fran "öppen"`, `till "åtgärdat"`, `av` verbatim, `datum == datetime.date.today().isoformat()` |
| 7 | Backwards & same-status: every illegal arrow of FR-8's two NO rows, on a live case | each `409 {"detail":"status kan bara bytas framåt"}` |
| 8 | `POST /api/arenden/999999/status {"till":"åtgärdat","av":"x"}` | `404 {"detail":"ärende finns inte"}`; same URL with `{"till":"klart","av":"x"}` → `422` (body-first order, E8) |
| 9 | Delete before/after avslutad | `409 {"detail":"ärendet kan bara raderas när det är avslutat"}` then, after FR-8 path, `204` + `GET` → `404 "ärende finns inte"` + id-reuse pin E7 |
| 10 | förfallna: case A `forefallodatum "2026-02-10"` status `öppen`; case B null date; case C `avslutad` with past date | `as_of=2026-02-10` → A absent (strictly-after); `as_of=2026-02-11` → A present, B and C absent; default as_of leg asserted with the seed-independent helper; `as_of="2026-02-31"` → `422` with detail `msg` exactly `"as_of måste vara ett giltigt ISO-datum (YYYY-MM-DD)"` |
| 11 | Filters ANDed: two cases differing in status/typ/ansvarig | `?status=öppen&typ=fel&ansvarig=Anna Lindqvist` → exactly the intersection; unknown `status` word → `400 "okänt status"`; unknown `typ` → `400 "okänd typ"`; `ansvarig=anna lindqvist` → `200 {"items":[]}` (case-exact); empty filters `?status=` ignored |
| 12 | Duplicate rubriker: create twice with identical field values | both `201`, distinct ids; both listed |
| 13 | `POST /api/seed/reset` after creating + transitioning cases | `200 {"ok":true}`; `GET /api/arenden` → `{"items":[]}`; details `404` |
| 14 | Persistence: second `TestClient` on the same `BOSTADSRATT_DB` | created ärenden + full `transitions` intact |

Rendered/static-UI level (content assertions on served files, T04-A-7 idiom): served
`/js/views/arenden.js` contains verbatim `Ärenden`, `Inga ärenden`, `Skapa ärende`,
`Uppdatera status`, `Endast förfallna`, `data-status`; served `/js/router.js` contains the
registered route hash `arenden` with label `Ärenden`; all seven existing tab labels
(`Översikt, Lägenheter, Medlemmar, Ekonomi, Kalkyl, Granskning, Årsredovisning`) and hashes
remain present. Optional browser pass: tab renders, chip per row, error banner shows the
Swedish 409 text after an illegal move.

## Edge cases and error behavior

- **E1 — skip forward is legal** (FR-9 worked example): skipping `under-arbete` is not an
  error; the log records the path actually taken, not a canonical one.
- **E2 — same-status re-submit** (`öppen`→`öppen`) is 409, same string as backwards: the
  machine is strictly forward, and a no-op "update" must never write a log row.
- **E3 — terminal avslutad**: every move out of `avslutad` → 409; delete is the only legal
  exit and only when avslutad.
- **E4 — due-date day itself**: `as_of` exactly equal to `forefallodatum` → NOT förfallen
  (string-compare `<=` fails the strict `<`). One ISO day later → förfallen. Mirrors the
  app's strictly-after date semantics (`domain.py` ISO-string comparisons; the association's
  existing due-date ruling).
- **E5 — förfallna roster**: null-`forefallodatum` rows and `avslutad` rows never appear,
  regardless of as_of.
- **E6 — filter discipline**: enum filters 400 (`"okänt status"`, `"okänd typ"`), free-text
  `ansvarig` filter never errors — exact-match semantics can legitimately return zero rows;
  multiple filters AND; empty-string filter values ignored.
- **E7 — transition-row cleanup is observable**: after deleting an `avslutad` ärende, when
  SQLite reuses its id (no AUTOINCREMENT → a removed max id repeats), the new ärende's detail
  `transitions` is `[]` — no zombie rows from the predecessor.
- **E8 — validation order**: malformed BODY answers 422 even for an unknown id (framework
  runs pydantic before the handler); a valid body for an unknown id answers 404. Both orders
  are contract, not implementation noise.
- **E9 — duplicates are fine**: identical `rubrik` (even identical all-fields) creates a
  second ärende; identity is `id`, nothing else is unique.
- **E10 — reset under the new data** wipes both tables (FR-10); `PUBLISH_MODE=1` posture of
  `seed/reset` (403) is unchanged and untested here per the existing suite's coverage.

## Definition of PASS_TO_PASS

The suite the task studied must pass unchanged, files and assertions intact:
`tests/test_api.py`, `tests/test_cache_headers.py`, `tests/test_demo_guard.py`,
`tests/test_door.py`, `tests/test_granskning.py`, `tests/test_kalkyl.py`,
`tests/test_kalkyl_seed.py`, `tests/test_publish_gate.py` (with `tests/conftest.py` posture
preserved; new T11 tests may be ADDED as new files only). Additionally:

1. Every existing route keeps its `docs/ARCHITECTURE.md` contract byte-identically
   (response shapes, status codes, Swedish messages): `/api/units`, `/api/members`,
   `/api/rights`, `/api/transactions` CRUD + filters + `/bulk-avgift`, `/api/kalkyl`,
   `/api/granskning`, `/api/redovisning/*`, `/api/bokslut`, `/api/import/transactions.csv`,
   `/api/assumptions`, `/api/seed/reset`.
2. The member DELETE 409 (`"medlemmen refereras av rättighet"`) and unit DELETE 409 gain NO
   arende-related condition (FR-1: the strings must never enter those checks).
3. Door-gate (both postures) and demo write-guard behavior unchanged; `/api/arenden*`
   inherits both like every other route; `no-store` headers apply to the new endpoints like
   every `/api/` response.
4. The seven existing SPA tabs keep exact labels, hashes and order; `years.js`, `ui.js`
   helpers and every existing view keep working unmodified (reuse, do not fork).
5. `docs/ARCHITECTURE.md` is EXTENDED (new router row + new API rows); rewrites of the
   pinned existing rows are not allowed.

## Data and seed hooks

- Seed dataset UNCHANGED (36 units `1/1…6/6`, 10 members Anna Lindqvist … Nils Larsson,
  transactions 2023–2025, bokslut 2023+2024, assumptions). `arenden` and
  `arende_transitions` start EMPTY on a fresh seed — acceptance row 1's natural posture.
- Valid roster values for tests: `ansvarig` `"Anna Lindqvist"`, `"Erik Nilsson"`,
  `"Nils Larsson"` (fornamn + space + efternamn, FR-3 contract); `enhet` `"1/1"`, `"2/3"`,
  `"6/6"`.
- `as_of` (FR-4) is the built-in determinism hook for the förfallna derivation — no clock
  patching. The transition log's `datum` is intentionally NOT as_of-parameterized (server
  date at write time, clarifications Q9); tests assert it against
  `datetime.date.today().isoformat()` — the same clock the server reads.
- Test isolation hooks are the existing ones: `BOSTADSRATT_DB` scratch file per module;
  `POST /api/seed/reset` (dev-only, 200 outside PUBLISH_MODE) now also wipes the two new
  tables (FR-10).
- Boot: pytest `TestClient` on `app.main:app`; live posture per §Boot contract.

## Absence-proof

None of the feature's terms exists in the repo before this task. Run from the clone root at
HEAD `9a9402f` (clean tree); `git grep` exit 1 with no output IS the empty result. Re-run
2026-12-18 — every command printed nothing (0 files) except the two recorded incidental
notes below:

```
$ git grep -il ärende ; git grep -il ärenden ; git grep -il arende ; git grep -il arenden
(0 files each — the F12 pre-screen feature term, re-verified)

$ git grep -il ansvarig ; git grep -il prioritet ; git grep -il forefallodatum
$ git grep -il förfallodatum ; git grep -il förfallna ; git grep -il "under-arbete"
$ git grep -il åtgärdat ; git grep -il avslutad
(0 files each)

$ git grep -in rubrik
web/css/app.css:375:   tätare celler, mindre tabelltypsnitt, rubriker får brytas, små
åtgärdsknappar. */
(1 hit, RECORDED INCIDENTAL: the Swedish plural "rubriker" = headings, inside a CSS
comment — not a field name; the field name `rubrik` itself has zero hits as an identifier)

$ git grep -in tgärd
(incidental existing UI usage ONLY — `Åtgärder` column headers in ekonomi.js/enheter.js/
medlemmar.js, the api.js 405 string, CSS comments. Per Non-goals: `åtgärd` is not a term of
this feature and the status word `åtgärdat` (zero hits above) is a distinct word; none of
these strings may be renamed.)
```
