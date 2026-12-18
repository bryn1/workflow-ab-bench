# T12 — Försäkring och skador (insurance log + per-year statistics)

Task spec for the BRF Syrsan admin app (FastAPI + stdlib sqlite3 backend in `app/`, vanilla
ES-module SPA in `web/`, pytest suite in `tests/`). Authored against the read-only clone at
HEAD `9a9402f`. This ticket EXTENDS the existing app; nothing that exists today is
re-specified. This file pins the product contract: API shapes, statuses, Swedish strings and
error behavior are binding; internal storage design is the builder's choice except where the
DDL below is explicitly pinned. Swedish strings are verbatim; everything else is English.
Length note: a task spec enumerates its whole acceptance contract, so it exceeds the 150-line
report norm. This document is SELF-CONTAINED: a coder who cannot read the app finds every
existing fact it relies on in §Context and §Pins on existing facts.

## §Context — what exists today (read-only surfaces T12 builds on)

The app is a single-port FastAPI service (`app/main.py`, entry `python app/server.py`,
`PORT` env, default 8651) serving `/api/*` JSON routers plus a static vanilla ES-module SPA
from `web/`. SQLite via stdlib `sqlite3`; the DB file is env `BOSTADSRATT_DB` (default
`bostadsratt.db` at repo root), auto-created and demo-seeded on first connect unless
`PUBLISH_MODE=1`. Errors raised by the app use FastAPI's shape `{"detail": <str>}`; the
existing endpoints keep that shape at 404/400/422 by raising `HTTPException` manually rather
than relying on pydantic auto-validation (whose default 422 body is `{"detail": [...]}` —
that default still applies to missing-required-key and non-integer-path-parameter cases, and
T12 matches existing endpoints exactly there). Dates are plain ISO `YYYY-MM-DD` strings; no
clock or time-zone conversion happens anywhere. A dev-only `POST /api/seed/reset` wipes and
re-seeds (403 only under `PUBLISH_MODE=1`, which the sealed harness does not set). Every
`/api/` response carries `Cache-Control: no-store` from a middleware keyed on the path
substring `/api/` — routes added by T12 inherit it with zero work. The door-gate
(`SYRSAN_DOOR_TOKEN` cookie `syrsan_door`) and, when the door is UNSET, the per-visitor
`DemoWriteGuard` (10 writes/300 s on mutating methods) wrap every route automatically; the
new `/api/forsakringar/*` routes simply inherit both postures. The SPA nav is a hash router
(`web/js/router.js`, `ROUTES` array of `{hash, label, render}`; currently exactly seven tabs:
**Översikt, Lägenheter, Medlemmar, Ekonomi, Kalkyl, Granskning, Årsredovisning**); each view
is one ES module under `web/js/views/` exporting `render(el, params)`; a global year
parameter (`params.ar`, localStorage `brf.ar`, selector fed by `years.js`
`yearsPresent()`) reaches every view through `params`. Shared helpers live in
`web/js/api.js` (`api(path)` wrapper, throws `Error(detail)`, raw JSON never shown) and
`web/js/ui.js` (`el`, `openDrawer`, `toast`, `emptyState`, `skeletonList`, `fmtKr`,
`fmtKr2`, `fmtDate`, `monthLabel`). Existing units are rows with `id` and `beteckning`
("1/1" … "6/6"); `GET /api/units` returns `{"items": [...]}`.

The T12 delta: an insurance log — policies and damage claims — plus a per-year statistics
endpoint, plus one new SPA tab. No existing endpoint, table or view changes.

## User story

Som styrelseledamot i BRF Syrsan ska jag ha föreningens försäkringslogga i appen i stället
för i ett pärmblad. Jag registrerar varje policy (försäkringsbolag, polisnummer,
försäkringsperiod, månadspremie) och varje inkommen skadeanmälan (anmälningsdatum,
beskrivning, berörd lägenhet, självrisk och utbetalning när de blir kända) och följer
ärendet genom statusarna inrapporterad → bedömd → avslutad. När jag öppnar en årsvy vill jag
se årets antal skador, årets sammanlagda utbetalningar och årets totala premie — premien
beräknad från vilka policys som faktiskt gällde under året, månad för månad, oavsett vilken
dag policyn startade eller avslutades.

## Functional requirements

### FR-1 — Data model (DDL pinned; no seed rows; reset extended)

Two new tables, created idempotently at connect like the existing schema (`CREATE TABLE IF
NOT EXISTS`, `PRAGMA foreign_keys=ON` stays global):

```sql
CREATE TABLE IF NOT EXISTS policies (
  id INTEGER PRIMARY KEY, bolag TEXT NOT NULL, polisnummer TEXT NOT NULL UNIQUE,
  start TEXT NOT NULL, slut TEXT NOT NULL,
  premie_manad_ore INTEGER NOT NULL CHECK (premie_manad_ore > 0)   -- öre/month, exact int
);
CREATE TABLE IF NOT EXISTS skador (
  id INTEGER PRIMARY KEY, anmald TEXT NOT NULL, beskrivning TEXT NOT NULL,
  unit_id INTEGER, policy_id INTEGER,
  status TEXT NOT NULL DEFAULT 'inrapporterad'
    CHECK (status IN ('inrapporterad','bedömd','avslutad')),
  sjalvrisk_ore INTEGER, utbetalning_ore INTEGER
);
```

Deliberately, `unit_id`/`policy_id` carry **no** `REFERENCES` (FK) clauses: the references
are validated at the API level (404s below), a damage whose unit was later deleted SURVIVES
with its dangling `unit_id` (E5 — the T04 expected-records precedent, so the existing
`DELETE /api/units/{id}` 409-check over `rights`+`transactions` stays byte-identical), and
deleting a policy that skador reference is blocked by its own 409 rule (FR-3), never by a
cascade. The demo seed does NOT create policy or skade rows: on a fresh seed both lists are
empty. `POST /api/seed/reset` (dev-only) additionally deletes every `skador` row then every
`policies` row and re-seeds as today.

### FR-2 — Policies: list + create

- `GET /api/forsakringar/policies` → 200 `{"items": [...]}`, rows sorted by ascending `id`,
  each row exactly:
  `{"id": <int>, "bolag": <str>, "polisnummer": <str>, "start": "YYYY-MM-DD", "slut": "YYYY-MM-DD", "premie_manad_ore": <int>}`
- `POST /api/forsakringar/policies` body `{"bolag", "polisnummer", "start", "slut",
  "premie_manad_ore"}` (all five required) → 201 the created row (same key set).
- Money is **exact integer öre** (the ticket's pinned money twist for this feature):
  `premie_manad_ore` must be an integer-valued JSON number — `25000` and `25000.0` are
  accepted, `25000.5` is 422; it must be > 0.
- Date fields are validated by the app's existing ISO-date rule (P-2): exact shape
  `YYYY-MM-DD` AND a real calendar date (`2025-13-01`, `2025-02-30`, `20250315`, `2025-3-15`
  all fail).
- Validation runs in this pinned order; the FIRST failing check raises, so mixed-invalid
  bodies have one deterministic response: (1) `start` → 422 `"start måste vara ett giltigt
  ISO-datum (YYYY-MM-DD)"`; (2) `slut` → 422 `"slut måste vara ett giltigt ISO-datum
  (YYYY-MM-DD)"`; (3) `slut < start` → 422 `"slut måste vara senare än eller samma dag som
  start"` (same-day period is VALID); (4) `bolag` missing/blank → 422 `"bolag får inte vara
  tomt"`; (5) `polisnummer` missing/blank → 422 `"polisnummer får inte vara tomt"`;
  (6) non-integer value → 422 `"premie_manad_ore måste vara ett heltal (öre)"`; (7) `<= 0` →
  422 `"premie_manad_ore måste vara större än 0"`. Missing a required KEY entirely → the
  FastAPI default 422 (`{"detail": [...]}`), identical to existing endpoints.
- Duplicate `polisnummer` (an existing, non-deleted policy holds it, case-sensitive) → 409
  `"polisnummer < Polisnummer > finns redan"` — the value is interpolated verbatim,
  mirroring the existing `beteckning`-duplicate idiom.

### FR-3 — Policies: update + delete (no overlap rule anywhere)

- `PUT /api/forsakringar/policies/{pid}` — full replacement, same body and same validation
  order and messages as FR-2; unknown id → 404 `"policyn finns inte"`; the updated row is
  returned 200. `polisnummer` may be re-set to the value the SAME row already holds; any
  other row holding it → 409 (same message).
- `DELETE /api/forsakringar/policies/{pid}` → 204; 404 `"policyn finns inte"`. **While any
  skad has `policy_id` = that id → 409 `"policyn refereras av skador"`** (pinned reading:
  referential integrity, no cascade — the r_units delete-guard idiom). A successful delete
  frees its `polisnummer` for reuse.
- There is NO separate "close policy" operation and NO 409 for a period that "overlaps
  nothing": shortening `slut` so the policy overlaps a given year zero months is legal
  (that year's statistics simply show 0 premium from it). Overlap only ever *measures*
  (FR-7); it never blocks a write. See clarifications Q6.

### FR-4 — Skador: list + create

- `GET /api/forsakringar/skador` → 200 `{"items": [...]}`, rows sorted `(anmald, id)`
  ascending (the transactions list idiom), each row exactly:
  `{"id": <int>, "anmald": "YYYY-MM-DD", "beskrivning": <str>, "unit_id": <int|null>,
    "policy_id": <int|null>, "status": "inrapporterad"|"bedömd"|"avslutad",
    "sjalvrisk_ore": <int|null>, "utbetalning_ore": <int|null>}`
- `POST /api/forsakringar/skador` body `{"anmald", "beskrivning", "unit_id"?, "policy_id"?,
  "sjalvrisk_ore"?, "utbetalning_ore"?}` (`anmald` + `beskrivning` required; the rest
  optional/null-able) → 201 the created row. `status` is NEVER client-set: a created skada
  is always `"inrapporterad"`; a `status` key in the body is ignored.
- Validation order: (1) `anmald` → 422 `"anmald måste vara ett giltigt ISO-datum
  (YYYY-MM-DD)"`; (2) `beskrivning` missing/blank → 422 `"beskrivning får inte vara tom"`;
  (3) `unit_id` present but not integer-valued → 422 `"unit_id måste vara ett heltal"`;
  (4) `policy_id` present but not integer-valued → 422 `"policy_id måste vara ett heltal"`;
  (5) `sjalvrisk_ore` present and not integer-valued → 422 `"sjalvrisk_ore måste vara ett
  heltal (öre)"`, else negative → 422 `"sjalvrisk_ore får inte vara negativt"`; (6)
  `utbetalning_ore` likewise (`"utbetalning_ore måste vara ett heltal (öre)"` /
  `"utbetalning_ore får inte vara negativt"`). 0 is a valid öre amount (only the premium
  must be > 0). THEN the reference checks: `unit_id` that names no existing unit → 404
  `"enheten finns inte"`; `policy_id` that names no existing policy → 404 `"policyn finns
  inte"`. (Pinned reading: 404 for the new endpoints, per this ticket — not the old
  transactions create-time 400 `"enhets-id finns inte"`; that 400 stays byte-identical on
  the old endpoint. Clarifications Q3.)

### FR-5 — Skador: update + delete

- `PUT /api/forsakringar/skador/{sid}` — full replacement of the editable fields (`status`
  is not a body key and never changes here), same validation order/messages and the two 404
  reference checks as FR-4; unknown id → 404 `"skadan finns inte"`; if the EXISTING row's
  status is `"avslutad"` → 409 `"skadan är avslutad och kan inte ändras"` (checked BEFORE
  body validation). Success → 200 the updated row.
- `DELETE /api/forsakringar/skador/{sid}` → 204 (mirrors transaction delete: an existing row
  is always deletable); 404 `"skadan finns inte"`.

### FR-6 — The status machine (pinned, forward-only, one step)

`PATCH /api/forsakringar/skador/{sid}/status` body `{"status": "<word>"}` → 200 the updated
row. Checks in order: unknown id → 404 `"skadan finns inte"`; `<word>` not one of the three
machine words → 422 `"status måste vara inrapporterad, bedömd eller avslutad"`; then the
machine (current → requested): `inrapporterad → bedömd` and `bedömd → avslutad` are the ONLY
legal steps; anything else 409 with its own message — `inrapporterad → avslutad` → 409
`"status kan bara gå ett steg i taget: inrapporterad → bedömd → avslutad"`; `bedömd →
inrapporterad` (or any other backwards pair) → 409 `"status kan inte gå bakåt"`; from
`avslutad` to any word → 409 `"skadan är avslutad och kan inte ändras"`; `X → X` follows the
same rules as its class (same-word is a backwards-class no-op → the matching message above:
`inrapporterad`→`inrapporterad`/`bedömd`→`bedömd` → `"status kan inte gå bakåt"`,
`avslutad`→`avslutad` → `"skadan är avslutad och kan inte ändras"`). No GET ever mutates
status; only this endpoint moves it.

### FR-7 — GET /api/forsakringar/statistik/{ar} (the year statistics endpoint)

`ar` is an integer PATH parameter (explicit year; there is NO `as_of` and no other query
parameter — the endpoint reads only stored rows, never the clock). Out-of-range year → 404
`"okänt år"` (range 1900–2999, the existing `redovisning` year-check idiom); a non-integer
path segment (`abc`, `2026-01`) → the FastAPI default 422, byte-identical to `GET
/api/redovisning/{ar}` behavior today. Success → 200 exactly:

```json
{"ar": 2030, "antal_skador": 2, "summa_utbetalning_ore": 4550000, "premie_ore": 435000}
```

- `antal_skador` — number of skador whose `anmald` calendar year equals `ar` (its `YYYY`
  prefix), counting ALL THREE statuses (a report is attributed to the year it arrived).
- `summa_utbetalning_ore` — sum of `utbetalning_ore` over exactly those skador; null counts
  as 0. Attribution is by `anmald` year, never by closing (a skada has no closing date).
- `premie_ore` — the year's total premium from policies overlapping the year, computed by
  THE PINNED MONTH-OVERLAP RULE:
  A policy with period `[start, slut]` **covers calendar month m of year `ar` iff
  `start <= (sista dagen i m) AND slut >= (första dagen i m)`**. `premie_ore = Σ_policies
  premie_manad_ore × (antal täckta månader)` — pure integer arithmetic, no rounding, no
  day-pro-rating anywhere. A month is covered even by a single overlapping day (E2/E3).
- A valid year with no skador and no overlapping policies → 200 with all three values 0
  (state, not error; clarifications Q5).
- Overlapping policies (two policies covering the same month) BOTH count, in full — no
  dedup, no primary-policy logic (clarifications Q1).

### FR-8 — Worked example of the overlap math (hand-verified; every number below is
contractual and appears in the acceptance table)

Policy A: `start = 2025-03-15`, `slut = 2026-09-30`, `premie_manad_ore = 25000`.
Policy B: `start = 2024-01-01`, `slut = 2024-02-29`, `premie_manad_ore = 10000` (leap year).
Policy C: `start = 2025-06-01`, `slut = 2025-08-31`, `premie_manad_ore = 30000` (overlaps A).

| år | policy | month-by-month per the rule | mån | × premie | = |
|---|---|---|---|---|---|
| 2024 | B | jan: start 2024-01-01 ≤ 01-31 ✔, slut 02-29 ≥ 01-01 ✔; feb: slut 02-29 ≥ 02-01 ✔; mars–dec: slut 02-29 ≥ 03-01 ✘ | 2 | 10000 | **20000** |
| 2025 | A | jan–feb: start 03-15 ≤ 01-31 / 02-28 ✘; **mars**: start 03-15 ≤ 03-31 ✔ and slut ≥ 03-01 ✔; apr–dec ✔ (slut 2026-09-30 ≥ each first) | 10 | 25000 | 250000 |
| 2025 | C | jun, jul, aug: start ≤ each sista dag ✔, slut 08-31 ≥ each första dag ✔; sep: slut 08-31 ≥ 09-01 ✘ | 3 | 30000 | 90000 |
| 2025 | Σ | 250000 + 90000 (A and C overlap jun–aug — both count in full) | | | **340000** |
| 2026 | A | jan–sep: start 2025-03-15 ≤ each sista dag ✔ and slut ≥ each första dag ✔ (sep: 09-30 ≥ 09-01 ✔); **okt–dec: slut 2026-09-30 ≥ 10-01 ✘** | **9** | 25000 | **225000** |
| 2027 | A | slut 2026-09-30 ≥ 2027-01-01 ✘ | 0 | — | **0** |

Trace check of the ticket's stated example: policy `2025-03-15..2026-09-30` overlapping 2026
= januari–september = 9 months ✔ (2026 `premie_ore = 9 × 25000 = 225000`).

### FR-9 — New SPA tab registered in the nav

A new tab with the exact label `Försäkring` is added to the SPA nav between `Kalkyl` and
`Granskning`, hash route `#/forsakring`, rendered by a new ascii-named module
`web/js/views/forsakring.js` exporting `render(el, params)` (the ARCHITECTURE filename rule;
`forSAKRING.js`-style hacks forbidden). The seven existing tabs keep their exact labels,
hashes and relative order; unknown-route behavior is unchanged.

### FR-10 — View behavior (strings pinned verbatim)

The view shows: heading `Försäkring och skador`; primary buttons `Ny policy` and `Ny skada`
opening the existing drawer (`openDrawer`) with forms posting FR-2/FR-4; a section heading
`Policys` (table: Bolag, Polisnummer, Period `fmtDate(start) – fmtDate(slut)`, Premie/mån
via `fmtKr2(premie_manad_ore / 100)`) and a section `Anmälda skador` (table: Anmäld
`fmtDate`, Beskrivning, Lägenhet = the unit's `beteckning` resolved from `GET /api/units`
else `—`, Självrisk/Utbetalning via `fmtKr2(ore / 100)` or `—`, status chip carrying a
`data-status` attribute with the exact API value and Swedish label `Inrapporterad` /
`Bedömd` / `Avslutad`); row actions `Bedöm` on `inrapporterad` rows and `Avsluta` on
`bedömd` rows calling FR-6 then re-rendering WITHOUT full page reload — NO action is offered
on `avslutad` rows. An `Årsstatistik` strip reads the globally selected year `params.ar` and
calls FR-7, displaying the labels `Antal skador`, `Summa utbetalning`, `Premie` with
amounts via `fmtKr2(ore / 100)`. API öre are NEVER displayed as öre — the view is kr via the
existing helpers. The API is reached only through `api.js` (absolute paths forbidden; its
error-banner discipline — raw JSON never shown — applies unchanged). While loading: the
existing skeleton; with NO policies AND NO skador: `emptyState` with title
`Inga försäkringar än` and description `Lägg till en policy eller anmäl en skada.`.
DESIGN.md posture otherwise (375px, money right-aligned, status badges).

### FR-11 — Persistence and reset hygiene

Rows live in the app's existing SQLite DB and survive a server restart (same
`BOSTADSRATT_DB`). `POST /api/seed/reset` clears both new tables (FR-1); after a reset
`GET .../policies` and `GET .../skador` return `{"items": []}` and FR-7 returns zeros for
every year. The existing 403-under-`PUBLISH_MODE` posture of reset is unchanged.

### FR-12 — Docs stay true

`docs/ARCHITECTURE.md` gains the five new route rows in its pinned API table, a file-tree row
for the new router module and the new view, and a DDL block for the two tables — an
EXTENSION only; no existing documented row changes (same rule as T04 PASS_TO_PASS #5).

## Non-goals

- No changes to any existing endpoint contract, table, seed row or view — response shapes,
  status codes and Swedish messages of everything listed in §Context stay byte-identical
  (PASS_TO_PASS). In particular `DELETE /api/units/{id}` keeps its rights+transactions
  409-check unchanged, and the transactions create-time `400 "enhets-id finns inte"` stays
  exactly where it is.
- No insurance-broker or trygghetsbolag API integration; no PDF/claim-form generation; no
  e-post/SMS reminders to members or bolag.
- No deductible math, no "is this payout larger than the premium" cross-field rules —
  självrisk and utbetalning are free optional numbers (clarifications Q4).
- No as_of/clock parameter on statistics; no partial-month (day-count) proration of premium;
  no pro-rating on days, only whole covered calendar months (FR-7).
- No amortization/valuation concepts; the log never writes to `transactions` — insurance
  money does NOT enter the bokföring in this ticket.
- No multi-insurance-company contract modeling (start/slut per policy is the whole period
  model); no automatic renewal.
- Status history (who changed it, when) is not stored — only the current machine status.

## Acceptance surface

All checks run like the existing suite (see §Boot contract): `pytest` with
`fastapi.testclient.TestClient` on `app.main:app` against an isolated `BOSTADSRATT_DB` file,
plus content assertions on served SPA files. Each row is assertable from a clean seeded DB.

| # | Leg (FR) | Check |
|---|---|---|
| 1 | Fresh seed | `GET /api/forsakringar/policies` → `{"items": []}`; `GET /api/forsakringar/skador` → `{"items": []}`; `GET /api/forsakringar/statistik/2024` → 200 `{"ar":2024,"antal_skador":0,"summa_utbetalning_ore":0,"premie_ore":0}` |
| 2 | FR-2 happy + dup | create A (`2025-03-15`,`2026-09-30`,25000) → 201, key set exactly the six pinned keys; re-create with same `polisnummer` → 409 `"polisnummer <value> finns redan"` |
| 3 | FR-8 premium math | create A, B, C → statistik `2024`.premie_ore = 20000; `2025` = 340000; `2026` = 225000; `2027` = 0 |
| 4 | FR-2 validation | `start` `"2025-13-01"` → 422 + exact message; `slut` `"2026-09-31"` → 422; `slut < start` → 422 exact message; same-day period (`2025-05-05..2025-05-05`) → 201; `premie_manad_ore` 25000.5 → 422; 0 → 422; empty `bolag` → 422 |
| 5 | FR-4 create skada | create with only `anmald`+`beskrivning` → 201 status `"inrapporterad"`, four optional keys present and null; with `unit_id` = real unit id → row echoes it; `unit_id` unknown → 404 `"enheten finns inte"`; `policy_id` unknown → 404 `"policyn finns inte"`; `anmald` `"2026-02-30"` → 422 exact message |
| 6 | FR-6 machine | skada → `bedömd` 200 (row status flips); → `avslutad` 200; `avslutad`→`bedömd` → 409 `"skadan är avslutad och kan inte ändras"`; fresh `inrapporterad`→`avslutad` → 409 step message; `bedömd`→`inrapporterad` → 409 backwards; word `"klar"` → 422; unknown id → 404 |
| 7 | FR-7 attribution | skada X `anmald` `2025-12-20` `utbetalning_ore` 3000000 and skada Y `anmald` `2026-01-05` `utbetalning_ore` 1550000, Z null payout `2026-06-01` → `2025`: antal 1, summa 3000000; `2026`: antal 2, summa 1550000; Z counted in antal (all statuses) |
| 8 | FR-3 delete-guard | `DELETE` policy that skada X references → 409 `"policyn refereras av skador"`; `DELETE` skada X → 204; policy delete → 204; re-create a policy with the freed `polisnummer` → 201 |
| 9 | FR-3 update | `PUT` policy unknown id → 404 `"policyn finns inte"`; valid PUT changes bolag+slut, 200; PUT to another policy's `polisnummer` → 409; `PUT` then `GET statistik` reflects the new period (recompute on read) |
| 10 | FR-5 | skada on avslutad row → 409 exact; on öppen row PUT edits fields, status stays `bedömd`; DELETE open skada → 204 then 404 on GET-by-delete-side-effects via list |
| 11 | FR-7 boundaries | one-day policy `2026-06-15..2026-06-15` (premie 12345) → statistik `2026`.premie_ore = 12345 (June only); policy `2026-01-31..2026-01-31` counts January; policy `2026-02-01..2026-02-01` counts February |
| 12 | FR-7 year errors | `statistik/3000` → 404 `"okänt år"`; `statistik/abc` and `statistik/2026-01` → FastAPI-default 422, identical shape to `redovisning/abc` |
| 13 | FR-11 | persistence: second `TestClient` on the same DB file sees the rows; `POST /api/seed/reset` → policies/skador empty, statistik year → zeros |
| 14 | FR-9/FR-10 SPA | crawler module-graph BFS from served `index.html` reaches `/js/views/forsakring.js`; that file contains verbatim `Försäkring och skador`, `Ny policy`, `Ny skada`, `Bedöm`, `Avsluta`, `data-status`, `Inga försäkringar än`; `GET /js/router.js` contains the quoted route key `forsakring` and the quoted label `Försäkring`; all seven existing labels and hashes still present |
| 15 | middleware/gate | a `GET /api/forsakringar/policies` response carries `Cache-Control: no-store`; with the door env set (collection posture) an unauthenticated request to a new route gets the same 401 door page as any existing route |

## Edge cases and error behavior

- **E1 — overlapping policies** (acceptance #3): A and C both cover 2025-06..08; BOTH
  premiums count in full for those months. No dedup, no "primary policy" concept.
- **E2 — one-day period**: `2026-06-15..2026-06-15` covers exactly June of 2026 (the single
  day lies inside the month) → 1 month.
- **E3 — day-boundary at the month seam**: a policy starting on the LAST day of a month
  covers that month (`start ≤ 31`); one ending on the FIRST day of a month covers that month
  (`slut ≥ 01`). Acceptance #11 pins both.
- **E4 — leap-year end**: policy B ends `2024-02-29` — a real date (2024 leap), February
  2024 counts; `2024-02-30` as `slut` → 422 (the helper rejects it as a calendar date).
- **E5 — unit deleted while referenced by a skada**: `DELETE /api/units/{id}` keeps its
  existing behavior UNCHANGED (it checks only rights+transactions), so a unit whose only
  reference is a skada CAN be deleted; the skada survives with its now-dangling `unit_id`,
  keeps appearing in list and statistics, and the UI shows `—` for its Lägenhet. New skador
  naming the gone unit → 404. (Expected-records precedent, T04 E5.)
- **E6 — delete-policy vs skador**: pinned 409 (FR-3); the operator path is: delete the
  skador first (or re-point them via PUT), then the policy. Nothing cascades, ever.
- **E7 — empty year is state**: any in-range year with no data → 200 zeros (never 404); only
  out-of-range years 404. A typo'd year string that isn't an integer → the FastAPI 422.
- **E8 — avslutad is a write-lock**: PUT skada and PATCH status both 409 on avslutad rows
  with the same message; DELETE stays allowed (audit corrections go through delete).
- **E9 — status `X → X`**: no silent 200; falls in its class (backwards/no-op → 409, FR-6).

## Boot contract (mirror of the frozen T03/T04 posture; pinned here so the sealed suite and
a code-blind builder agree without reading the repo)

- Tests: `python -m pytest tests/ -q` from the repo root; `TestClient(app.main:app)`;
  `BOSTADSRATT_DB` env to a fresh scratch file per module (the existing `tests/test_api.py`
  pattern); existing `tests/conftest.py` collection posture (door env armed at import time,
  which skips the DemoWriteGuard token bucket; `PUBLISH_MODE` unset so `POST /api/seed/reset`
  answers 200). New T12 tests may be ADDED as new files only.
- Server legs (if any): entry `python app/server.py` from repo root, binds `PORT` env
  (clone default 8651) on loopback; DB via `BOSTADSRATT_DB`; harness may arm the door with
  cookie `syrsan_door`.
- SPA legs: BFS over the served page's import graph (script srcs + `from`/`import()`
  specifiers, urljoin-resolved) — no path guessing; content assertions on served files.
- Money convention inside THIS ticket: API integers are öre; every API leg above asserts
  exact integer equality (no float tolerance anywhere — there is no float in the arithmetic).

## Definition of PASS_TO_PASS

The suite the task studied must pass unchanged, files and assertions intact:
`tests/test_api.py`, `tests/test_cache_headers.py`, `tests/test_demo_guard.py`,
`tests/test_door.py`, `tests/test_granskning.py`, `tests/test_kalkyl.py`,
`tests/test_kalkyl_seed.py`, `tests/test_publish_gate.py` (with `tests/conftest.py` posture
preserved). Existing routes unchanged: app boots; `/api/units` CRUD + its delete 409-check,
`/api/members`, `/api/rights`, `/api/transactions` (incl. filters, create-time `400
"enhets-id finns inte"`, totals) , `/api/transactions/bulk-avgift`,
`/api/import/transactions.csv`, `/api/kalkyl`, `/api/granskning`, `/api/redovisning/*` (incl.
the `"okänt år"` 404), `/api/bokslut`, `/api/assumptions`, `/api/seed/reset` respond exactly
as today (shapes, codes, Swedish messages). The seven existing SPA tabs keep exact labels,
hashes and order; the existing year selector, `years.js` and the money helpers are reused,
not forked.

## Data and seed hooks

- Seed is UNCHANGED (36 units `1/1…6/6`, 10 members with surnames Lindqvist–Larsson, tx
  2023–2025, bokslut 2023+2024, assumptions, granskningsdemo rows, `" (demo)"` suffixes).
  New tables start EMPTY — acceptance #1's zeros are the natural starting assertion.
- All test data is constructed through the new POST endpoints (no DB poking, no new seed
  rows, no new seed parameters). FR-7 reads are the built-in determinism hooks: no clock is
  consulted, so no `as_of` patching exists or is needed.
- `POST /api/seed/reset` restores the empty-new-tables posture (FR-11).

## Absence-proof

`git grep -il <term>` over the clone (all tracked files) returned ZERO files — each command
printed no output, exit 1 — for every feature term, VERIFIED 2026-12-18 at HEAD `9a9402f`
(clean tree):

```
$ for t in försäkring forsakring skada skador polis polisnummer premie självrisk sjalvrisk \
           bolag insurance policy policy_id inrapporterad bedömd bedomd avslutad \
           summa_utbetalning premie_manad anmald summa_utbetalning_ore; do
    git grep -il -- "$t" || true; done
(no output for ANY term; git grep exit 1 per term)
```

Honest scope note (recorded, not silently claimed): the plain word *utbetalning* is NOT
claimed absent — it already exists in existing granskning prose
(`app/domain.py` `"Utbetalning {belopp} kr den {datum} …"`, README) and as a substring of
`slutbetalning` in the seed/ARCHITECTURE. No COLLISION exists: the API keys
`summa_utbetalning_ore` / `utbetalning_ore`, and every other pinned name above, have zero
hits.

## Pins on existing facts (verified 2026-12-18 at HEAD `9a9402f`; each names its source)

- **P-1 — boot & error shape.** Entry `python app/server.py` binds `PORT` (default 8651);
  error bodies from manual raises are `{"detail": <str>}`; FastAPI's default
  `{"detail": [...]}` applies to missing-key and non-int path params (sources: `app/main.py`,
  `app/server.py`, `app/r_tx.py` raises, `app/r_redovisning.py` path ints).
- **P-2 — the ISO-date helper.** The app's existing strict ISO check is
  `is_valid_iso_date` in `app/r_tx.py` (regex `^\d{4}-\d{2}-\d{2}$` AND
  `datetime.date.fromisoformat`), also imported by `app/r_import.py`. T12 mirrors ITS
  semantics exactly (shape + real calendar date) — a builder may reuse the function or
  re-implement it identically. (Note for the record: the orchestrator's dispatch brief said
  "domain.py"; the helper VERIFIABLY lives in `r_tx.py` — the semantics, not the file, are
  what mirror.)
- **P-3 — the year-check idiom FR-7 mirrors.** `app/r_redovisning.py::_check_year`:
  `1900 <= ar <= 2999` else `HTTPException(404, "okänt år")` on an int path param.
- **P-4 — the reference-guard idiom FR-3 mirrors.** `app/r_units.py::delete_unit`: a
  reference-count probe first, then `409` with a Swedish `"… refereras av …"` message; the
  units 409-check itself (rights+transactions only) is PASS_TO_PASS-frozen.
- **P-5 — the duplicate 409 idiom FR-2 mirrors.** `create_unit` raises 409
  `f"beteckning {body.beteckning} finns redan"` on `sqlite3.IntegrityError` over a UNIQUE
  column (source: `app/r_units.py`).
- **P-6 — the list orderings FR-1/FR-2/FR-4 pin.** Units `ORDER BY id`; transactions
  `ORDER BY datum, id` (sources: `app/r_units.py`, `app/r_tx.py`).
- **P-7 — SPA surface facts of FR-9/FR-10.** `web/index.html` loads `./js/router.js`
  (relative); `web/js/router.js` `ROUTES` is the seven-entry array quoted verbatim in
  §Context; `web/js/ui.js` exports `fmtKr`, `fmtKr2`, `fmtDate`, `el`, `openDrawer`,
  `emptyState`, `skeletonList`; `web/js/years.js::yearsPresent()` feeds the global year
  select; `api.js` derives its base from the document URL (absolute paths forbidden) and
  surfaces `detail` strings in the error banner.
- **P-8 — middleware coverage.** `NoStoreApi` tags every response whose path contains
  `/api/` (substring test, prefix-safe) — `/api/forsakringar/*` inherits `no-store` with no
  work; door-gate wraps the static mount and all `/api/**`; DemoWriteGuard applies only
  while the door is UNSET (source: `app/main.py`, `app/door.py`, `app/demo_guard.py`).
- **P-9 — öre-in-INTEGER precedent inside `transactions` NONE.** Existing money is REAL kr
  (`transactions.belopp REAL`); the öre-integer rule is NEW to this ticket only and touches
  no existing money path — the PASS_TO_PASS totals above are kr as ever (source: `app/db.py`
  schema). Recorded so no reader "unifies" the two conventions.

## Amendments (pre-freeze)

Append-only section (nothing above it changes after freeze). This draft carries no
amendments yet — MC 13495 oracle screening of the sealed tests will append its pins here at
freeze time.
