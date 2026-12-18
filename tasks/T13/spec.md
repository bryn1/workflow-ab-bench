# T13 — Laddstolpar: EV laddningssessioner, pris per kWh och månadsv-statistik (add-on to BRF Syrsan)

Task spec for the BRF Syrsan admin app (FastAPI + stdlib sqlite3 backend in `app/`, vanilla
ES-module SPA in `web/`, pytest suite in `tests/`). Authored against the read-only clone at
HEAD `9a9402f`. This ticket EXTENDS the existing app; nothing that exists today is
re-specified or modified (Non-goals). T13 builds on exactly the existing units table, the
existing hash-router nav, the existing seed, and the existing `{"detail": str}` error shape.

**Self-containedness (T03/T04 lesson):** the one-shot API arm of the A/B cannot read the
repo, so every EXISTING fact this task needs is pinned below — boot contract, the strict
month regex mirrored byte-exact from `app/r_tx.py`, the seeded unit roster, the seven
existing tab labels, the seed/reset posture. The agent-chain arm may additionally read the
code; both arms implement the SAME contract. Swedish UI strings and error details are
verbatim and byte-exact; everything else is English. Every FR is checkable by pytest /
HTTP / served-file content assertion without human judgment.

## Context

- **Stack/layout (existing, unchanged):** Python 3 + FastAPI + uvicorn + stdlib `sqlite3`;
  routers in `app/r_*.py` mounted in `app/main.py`; static SPA served from `web/` on the
  same port; money = REAL SEK; dates = plain ISO strings; no Node build step. File hygiene:
  view modules are one file per view with ASCII filenames (`laddstolpar.js`, never
  `lägenheter.js`-style names) per `docs/ARCHITECTURE.md`.
- **Boot contract (pinned; the sealed suite runs exactly this):** server entry
  `python app/server.py` run from the repo root, binding `0.0.0.0:$PORT` (default 8651);
  DB file via env `BOSTADSRATT_DB` (fresh file auto-creates + auto-seeds unless
  `PUBLISH_MODE=1`); door-gate: with env `SYRSAN_DOOR_TOKEN` SET every request needs cookie
  `syrsan_door` == token (the harness's conftest collection posture arms the door at import
  and clears it before tests, exactly as the existing `tests/conftest.py` does); with
  `PUBLISH_MODE` unset `POST /api/seed/reset` answers `200 {"ok": true}`. Pytest posture:
  `fastapi.testclient.TestClient` on `app.main:app` with an isolated `BOSTADSRATT_DB` file.
- **Feature surface added by T13:** backend = ONE new router module `app/r_laddning.py`
  (mounted in `app/main.py`) + three new tables in `app/db.py` SCHEMA + seed/reset hygiene;
  frontend = ONE new view module `web/js/views/laddstolpar.js` + ONE new entry appended to
  the `ROUTES` array in `web/js/router.js`. No other existing file changes except the
  `docs/ARCHITECTURE.md` extension (FR-9).
- **Seeded data T13 reads (verbatim clone facts):** 36 units `beteckning "v/i"`
  (våning 1–6 × 1–6), unit id 1 = `"1/1"`, unit id 2 = `"1/2"`; transactions 2023–2025
  only (nothing 2026+); the laddning tables are EMPTY on a fresh seed — every T13 row is
  created through the new API.

## User story

Som kassör i BRF Syrsan har föreningen satt tre laddstolpar för elbilar i garaget.
Varje gång en boende laddar registrerar jag en laddningssession: vilken stolpe, vilken
lägenhet, start och slut, och hur mycket kWh mätaren visar. Styrelsen sätter priset i
kronor per kWh — ett enda aktuellt nyckeltal som ändras via en endpoint. En gång i
månaden tittar jag på statistiken per lägenhet: total kWh och vad det blir i kronor, som
underlag till nästa styrelsemötes utdebitering. Två sessioner får aldrig överlappa samma
stolpe, och el-kostnaden ska ALDRIG in i bokföringen automatiskt — registret är ett
underlag, inte ett flöde.

## Functional requirements

### FR-1 — Data model (DDL added verbatim to `app/db.py` SCHEMA)

```sql
CREATE TABLE IF NOT EXISTS laddstolpar (
  id INTEGER PRIMARY KEY, nummer TEXT NOT NULL UNIQUE,
  enhet_id INTEGER                                  -- nullable; NO REFERENCES clause
);
CREATE TABLE IF NOT EXISTS laddningssessioner (
  id INTEGER PRIMARY KEY, stolpe_id INTEGER NOT NULL,
  enhet_id INTEGER NOT NULL, start TEXT NOT NULL, slut TEXT NOT NULL,
  forbrugt_kwh TEXT NOT NULL                        -- decimal string, exactly 2 decimals
);
CREATE TABLE IF NOT EXISTS laddning_pris (
  id INTEGER PRIMARY KEY CHECK (id = 1),            -- singleton row
  pris_kr_per_kwh TEXT NOT NULL DEFAULT '2.50'
);
```

`enhet_id` carries NO foreign key on purpose: laddning rows must NEVER enter the existing
`DELETE /api/units/{id}` 409 reference check (which counts only `rights` +
`transactions`, `app/r_units.py`) and must never cascade — a unit with charging history
stays deletable exactly as today. Validation of `enhet_id` lives in the API layer.
`stolpe_id` references `laddstolpar.id` in code; there is no stolpe delete endpoint (FR-4),
so that reference can never dangle. Ids are SQLite rowids, ascending per table in creation
order.

**Zero-transaction guard (binding, mirrors the T04 zero-write rule):** no request under
`/api/laddning/*` ever writes to, or changes, `transactions` (nor `bokslut`,
`assumptions`, `units`, `members`, `rights`). The existing 11-value `kategori` CHECK is
untouched — no new category. After ANY sequence of laddning calls, `GET /api/transactions`
for every filter combination and `GET /api/redovisning/2024` and `/api/redovisning/2023`
are byte-identical to before.

### FR-2 — Money and kWh format, rounding (pinned exact)

- `forbrugt_kwh` and `pris_kr_per_kwh` are JSON **strings** matching `^[0-9]+\.[0-9]{2}$`
  (non-negative, dot separator, exactly two decimals; `"0.00"` is a legal kWh value; a
  price of `"0.00"` is NOT — FR-3). A JSON number, `"4,00"`, `"4.0"`, `"-1.00"`, `""` or a
  missing key all fail this shape rule.
- `beraknad_kostnad` (per session) and `kostnad_kr` (per unit / totals) are JSON **numbers**
  (the app's money posture), computed AT READ TIME from the CURRENT `pris_kr_per_kwh`:
  `round(float(forbrugt_kwh) * float(pris_kr_per_kwh), 2)` — Python's built-in `round`,
  i.e. half-to-even (banker's rounding) to the öre, the identical rounding the existing
  bulk-avgift booking applies (`round(areal_m2 * pris, 2)`). This is contractual:
  `1.875 → 1.88` and `3.125 → 3.12` (Worked example), NOT half-up.
- Group totals sum the already-rounded per-session costs and then apply one outer
  `round(..., 2)`; the outer round only strips float-sum noise and never moves a value at
  realistic magnitudes. kWh totals sum the parsed values and are rendered
  `"%0.2f"` as strings. Totals are exact sums of the shown per-session numbers.
- Prices never re-write stored rows: changing the price re-prices every read
  (sessions list + statistik), while `GET /api/laddning/sessions` keeps echoing the
  stored `forbrugt_kwh` byte-identically.

### FR-3 — Price config: GET/POST /api/laddning/pris

`GET /api/laddning/pris` → `200 {"pris_kr_per_kwh": "<current>"}`; on a fresh database
(with no POST yet) `{"pris_kr_per_kwh": "2.50"}`.
`POST /api/laddning/pris` body `{"pris_kr_per_kwh": "<string>"}` → `200` with the same
shape and the new value; the value must satisfy the FR-2 string shape AND be strictly
greater than zero; anything else →
`422 {"detail": "pris_kr_per_kwh måste vara en positiv sträng med två decimaler"}`.
The setting persists across restarts (same `BOSTADSRATT_DB`).
`POST /api/seed/reset` (existing contract unchanged) resets it to `"2.50"`.

### FR-4 — Stolpar: POST/GET /api/laddning/stolpar

`POST /api/laddning/stolpar` body `{"nummer": <string>, "enhet_id": <int|null>}` —
`enhet_id` is the OPTIONAL unit coupling and is a REQUIRED key whose value may be null.
Success → `201 {"id", "nummer", "enhet_id"}`.
Validation order, first failure wins:
1. `nummer` not a string, or empty after `.strip()`, or longer than 64 characters →
   `422 {"detail": "nummer måste vara en sträng på 1–64 tecken"}`;
2. `enhet_id` present but not an integer and not null (JSON booleans rejected) →
   `422 {"detail": "enhet_id måste vara ett heltal eller null"}`;
3. `enhet_id` an integer with no such unit → `404 {"detail": "enheten finns inte"}`;
4. `nummer` equal BYTE-EXACT (case-sensitive, no trim) to a stored `nummer` →
   `409 {"detail": "laddstolpe med nummer {nummer} finns redan"}` with `{nummer}` the
   body's value inserted verbatim.
`GET /api/laddning/stolpar` → `200 {"items": [{"id", "nummer", "enhet_id"}]}` sorted by
id ascending, `[]` on a fresh seed. There is NO delete or edit for stolpar (Non-goals).

### FR-5 — Sessions: POST /api/laddning/sessions

Body: `{"stolpe_id": <int>, "enhet_id": <int>, "start": <str>, "slut": <str>,
"forbrugt_kwh": <money-shaped string>}` — all five keys required.
`start`/`slut` are naive local wall-clock strings matching `^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$`
with a REAL calendar date (day-of-month exists; the `date.fromisoformat` discipline of
`app/r_tx.py is_valid_iso_date` applied to the date part) and hour `00–23`, minute `00–59`.
Because the format is fixed-width and zero-padded, plain string comparison equals
chronological order — comparisons are defined lexicographically on these strings.

Success → `201` with the SESSION OBJECT:
`{"id", "stolpe_id", "stolpe_nummer", "enhet_id", "beteckning", "start", "slut",
"forbrugt_kwh", "beraknad_kostnad"}` — `stolpe_nummer` and `beteckning` resolved from the
stolpe and the unit AT READ TIME (`beteckning` null if the unit has since been deleted;
`forbrugt_kwh` echoed byte-exact; `beraknad_kostnad` per FR-2).

Validation order, first failure wins (this order is contractual):
1. shape 422 (any one of): `stolpe_id`/`enhet_id` missing, non-integer or boolean →
   `{"detail": "stolpe_id och enhet_id måste vara heltal"}`; `start` malformed →
   `{"detail": "start måste vara YYYY-MM-DDTHH:MM"}`; `slut` malformed →
   `{"detail": "slut måste vara YYYY-MM-DDTHH:MM"}`; `forbrugt_kwh` failing FR-2 shape →
   `{"detail": "forbrugt_kwh måste vara en sträng med två decimaler"}` (checks run in the
   listed key order; the first failing key's message answers);
2. `stolpe_id` unknown → `404 {"detail": "laddstolpe finns inte"}`;
3. `enhet_id` unknown → `404 {"detail": "enheten finns inte"}`;
4. `slut < start` (lexicographic) → `400 {"detail": "slut får inte ligga före start"}` —
   `slut == start` (zero-length session) is legal;
5. OVERLAP CONFLICT → `409 {"detail": "laddstolpen är upptagen under den tidsperioden"}`.
   The candidate `[start, slut)` conflicts with a STORED session on the SAME `stolpe_id`
   iff `start < stored.slut AND slut > stored.start` (half-open intervals: touching
   endpoints never conflict — a handover at exactly the same minute is legal). Detection
   runs against stored rows only; the candidate is never inserted before the check, and a
   409 has zero side effects.

Every non-2xx response from `/api/laddning/*` carries body exactly
`{"detail": <one of the Swedish strings above>}` — these routes raise it explicitly
(FastAPI's default validation-array 422 never answers for a failure listed here).

### FR-6 — Sessions: GET /api/laddning/sessions and DELETE

`GET /api/laddning/sessions` → `200 {"items": [<session objects>]}` ordered
`(start, id)` ascending — the same direction as `GET /api/transactions`
(`ORDER BY datum, id`). No pagination.
`DELETE /api/laddning/sessions/{id}` → `204` (no body) for ANY existing session, whatever
its dates — deletion is always allowed because aggregation is read-time (FR-7), nothing
is frozen. Unknown id, non-integer id in the path →
`404 {"detail": "laddningssession finns inte"}`. There is no PUT — a wrong session is
deleted and re-posted.

### FR-7 — Monthly statistics: GET /api/laddning/statistik?manad=YYYY-MM

`manad` is REQUIRED and must match the app's existing strict month idiom byte-exact:
`^\d{4}-(0[1-9]|1[0-2])$` — the literal `_MANAD_YM_RE` / `BulkIn.pattern` from
`app/r_tx.py`. A bare month number is NOT accepted here (unlike the transactions filter,
which also takes 1–12; this contrast is deliberate and pinned — clarifications Q5).
Missing or any other value → `422 {"detail": "manad måste vara YYYY-MM"}` (the byte-exact
string the T03 contract idiom already established).

A session belongs to the calendar month of its `start` (`YYYY-MM-DD` prefix) — a session
crossing midnight or a month boundary counts in its START month only.

Success → `200`:

```json
{
  "manad": "2026-02",
  "pris_kr_per_kwh": "2.50",
  "enheter": [
    {"enhet_id": 1, "beteckning": "1/1", "antal_sessioner": 2,
     "forbrukt_kwh": "12.75", "kostnad_kr": 31.88},
    {"enhet_id": 2, "beteckning": "1/2", "antal_sessioner": 1,
     "forbrukt_kwh": "1.25", "kostnad_kr": 3.12}
  ],
  "totalt": {"antal_sessioner": 3, "forbrukt_kwh": "14.00", "kostnad_kr": 35.0}
}
```

- `enheter`: exactly those units having ≥ 1 session in the month, sorted by `enhet_id`
  ascending — units with no sessions are EXCLUDED (the roster is not padded, unlike the
  T03 reconciliation view); a deleted-but-referenced unit appears with `"beteckning": null`.
- `kostnad_kr` = outer-rounded sum of that group's per-session `beraknad_kostnad` values
  (FR-2); `forbrukt_kwh` = 2-decimal string sum of the group's kWh; `totalt` aggregates
  the month's sessions (not the shown rows) the same way.
- Empty month (valid `YYYY-MM`, zero sessions) → `200 {"manad": …, "pris_kr_per_kwh":
  …, "enheter": [], "totalt": {"antal_sessioner": 0, "forbrukt_kwh": "0.00",
  "kostnad_kr": 0.0}}` — a state, never an error.
- Every call recomputes from current rows and current price: after a DELETE or a price
  POST, the very next GET reflects it (no materialized aggregate anywhere).

### FR-8 — Persistence and reset hygiene

All three tables live in the same SQLite file and survive a server restart (same
`BOSTADSRATT_DB`). `POST /api/seed/reset` additionally deletes ALL `laddningssessioner`
and `laddstolpar` rows and resets `laddning_pris` to `"2.50"`; its response and posture
(`{"ok": true}`; 403 only under `PUBLISH_MODE=1`, which the harness does not set) are
byte-identical to the existing contract. After a reset, GET stolpar/sessions return `[]`
and GET pris returns `"2.50"`.

### FR-9 — New SPA tab "Laddstolpar" + docs stay true

A nav tab with the exact label `Laddstolpar` is ADDED at the END of the existing hash-router
`ROUTES` array in `web/js/router.js` (after `arsredovisning`), hash `#/laddstolpar`, hash
key `laddstolpar`, rendered by the new ASCII-named module
`web/js/views/laddstolpar.js` (`export function render(mount, params)` per the existing
view idiom; reuse `ui.js` helpers `el`, `emptyState`, `fmtKr2`, `monthLabel` — do not fork
them). The seven existing tabs keep their exact labels, hashes and relative order:
`Översikt, Lägenheter, Medlemmar, Ekonomi, Kalkyl, Granskning, Årsredovisning`;
unknown-route behavior unchanged. The view contains: heading `Laddstolpar`; the current
price displayed with the label `Pris per kWh`; a month selector inside the view (default:
the latest month present among stored sessions, else the current month); a statistik table
under the heading `Statistik` (columns Lägenhet / kWh / Kostnad via `fmtKr2`, right-aligned
money per DESIGN.md) with a totals row labeled `Totalt`; a session list under the heading
`Sessioner`; and for a month with no sessions the standard `.empty-state` with title
`Laddstatistik saknas`. The served module
`web/js/views/laddstolpar.js` must contain the six strings `Laddstolpar`, `Statistik`,
`Sessioner`, `Totalt`, `Pris per kWh`, `Laddstatistik saknas` verbatim.
`docs/ARCHITECTURE.md` is EXTENDED: one new router row for `app/r_laddning.py` and the new
endpoints appended to the pinned API table; no existing pinned row is rewritten.

## Non-goals

- **No bokföring, ever.** The feature never creates, edits or affects a `transactions`
  row, adds no `kategori`, and debits nothing — the statistik is an underlag the board
  books manually through the existing Ekonomi flows (FR-1 zero-transaction guard).
- No new auth or access layer: the door-gate and demo-write-guard postures apply to the
  new endpoints unchanged (they are ordinary `/api/*` mutations).
- No editing of sessions (no PUT) and no delete/edit of stolpar — the registers correct by
  delete-then-post (sessions) or grow-only (stolpar).
- No effekt/time-of-day pricing, no lastcurve, no connector types, no approval flows, no
  per-unit price overrides: ONE current price nyckeltal for the whole association.
- No CSV import/export of sessions; no timezone conversion (naive local wall-clock strings,
  compared as pinned by FR-5).
- No changes to any existing endpoint contract — their response shapes, status codes and
  Swedish messages stay byte-identical.

## Acceptance surface

| Verb | Path | Request | Success | Failure (byte-exact `{"detail": …}` unless noted) |
|---|---|---|---|---|
| GET | /api/laddning/pris | — | 200 `{"pris_kr_per_kwh": "<2-dec str>"}` | — |
| POST | /api/laddning/pris | `{"pris_kr_per_kwh": "<str>"}` | 200 same shape | 422 pris string |
| GET | /api/laddning/stolpar | — | 200 `{"items":[…]}` id asc, `[]` fresh | — |
| POST | /api/laddning/stolpar | `{"nummer", "enhet_id"}` (null ok) | 201 row | 422 nummer, 422 enhet_id, 404 enheten finns inte, 409 nummer dup |
| GET | /api/laddning/sessions | — | 200 `{"items":[…]}` (start, id) asc | — |
| POST | /api/laddning/sessions | full 5-key body | 201 session object | 422 ×4 shapes, 404 stolpe, 404 enhet, 400 slut<start, 409 overlap |
| DELETE | /api/laddning/sessions/{id} | — | 204 | 404 session |
| GET | /api/laddning/statistik?manad=YYYY-MM | — | 200 (shape FR-7; empty month zeros) | 422 manad |

All checks run like the existing suite (pytest + `TestClient` on `app.main:app`, isolated
`BOSTADSRATT_DB`, conftest collection posture; seed data created only via the API on a
fresh seed). Legs, each assertable from a clean seeded DB:

1. FR-3 GET pris on fresh seed → `200 {"pris_kr_per_kwh": "2.50"}`.
2. FR-4: POST `{"nummer":"P1","enhet_id":null}` → 201 id 1; POST `{"nummer":"P2",
   "enhet_id":1}` → 201; POST `{"nummer":"P1","enhet_id":null}` → 409
   `laddstolpe med nummer P1 finns redan`; POST `nummer` `""` → 422 nummer message; POST
   `enhet_id` `99` → 404 `enheten finns inte`; GET → 2 items id asc.
3. FR-5 worked seed (below): the three sessions create with `beraknad_kostnad` 1.88,
   30.0, 3.12 exactly; the second session (start == first `slut`) is the adjacency leg —
   201, not 409.
4. FR-5 conflicts: POST `2026-02-01T19:00–2026-02-01T21:00` on stolpe 1 → 409
   `laddstolpen är upptagen under den tidsperioden` and the session list is unchanged
   (zero side effects); POST `2026-02-01T18:00–2026-02-01T17:00` → 400
   `slut får inte ligga före start`; POST an identical duplicate of session 1 → 409;
   POST `stolpe_id` 99 → 404 `laddstolpe finns inte`; POST `forbrugt_kwh` `"12.0"` → 422
   kwh message; POST `start` `"2026-02-30T10:00"` → 422 start message (real-date rule).
5. FR-7 worked example: `GET …?manad=2026-02` → the JSON block below, byte-comparable,
   the two half-even results 1.88 and 3.12 included.
6. FR-7 validation: `manad=2026-13` → 422 `manad måste vara YYYY-MM`; `manad=6` → 422
   (bare number rejected HERE, contrasting the transactions filter); `manad` missing → 422.
7. FR-7 empty month: `?manad=2026-03` (sessions exist only in February) → 200, `enheter`
   `[]`, `totalt` zeros (`"forbrukt_kwh": "0.00"`, `kostnad_kr` 0.0).
8. FR-2/FR-3 re-price: POST pris `{"pris_kr_per_kwh": "3.75"}` → 200 → GET sessions
   shows `beraknad_kostnad` 2.81 / 45.0 / 4.69 and GET statistik 2026-02 shows 47.81 /
   4.69 / 52.5, while stored `forbrugt_kwh` strings are unchanged.
9. FR-6 delete: DELETE the unit-2 session → 204 → statistik 2026-02 now `enheter` with
   only enhet 1, `totalt` 2 sessions / `"12.75"` / 47.81; DELETE again → 404
   `laddningssession finns inte`.
10. FR-1 zero-tx guard: snapshot `GET /api/transactions` (`ar=2024`, `ar=2025`,
    `kategori=avgift`, no filter) + `GET /api/redovisning/2024` + `/api/redovisning/2023`
    before and after the whole laddning scenario → byte-identical.
11. FR-8: persistence via a second `TestClient` on the same DB file (sessions, stolpar,
    price `"3.75"` all survive); `POST /api/seed/reset` → 200 → GET stolpar/sessions `[]`,
    GET pris `"2.50"`, statistik 2026-02 → empty-month zeros.
12. FR-9 SPA: served `GET /js/views/laddstolpar.js` contains the six pinned strings
    verbatim; served `GET /js/router.js` contains hash `laddstolpar` and label
    `Laddstolpar`, and all seven existing tab labels/hashes remain; unknown route still
    renders "Sidan hittades inte" (existing behavior untouched).

## Edge cases and error behavior

- **E1 — adjacency boundary:** `start == stored.slut` on the same stolpe → 201 (half-open
  intervals, FR-5 step 5). `start == stored.slut` on a DIFFERENT stolpe obviously also fine.
- **E2 — exact duplicate and containment:** identical `[start, slut)` → 409; a candidate
  fully containing or fully inside a stored session → 409; a zero-length stored session
  (`start == slut`) conflicts with a candidate iff `start < slut_s AND slut > start_s` —
  a candidate merely touching it at the point does not conflict.
- **E3 — zero values:** `forbrugt_kwh` `"0.00"` → legal 201, `beraknad_kostnad` 0.0;
  negative or signed kWh is impossible by the shape rule (no sign in the pattern) → 422.
- **E4 — month ownership of a crossing session:** a session `2026-01-31T22:00 →
  2026-02-01T06:00` counts in 2026-01 only (start month); January statistik includes it,
  February statistik does not.
- **E5 — unit deleted mid-history:** unit 1 has rights/tx so it is not deletable in the
  seed — construct with a FRESH unit (`POST /api/units`, full row, per existing contract)
  and its session; `DELETE /api/units/{id}` → 204 (laddning rows must NOT enter that 409
  check); afterwards GET sessions/statistik keep the history with `"beteckning": null` and
  DELETE of the session still returns 204.
- **E6 — manad seam:** the statistik endpoint takes ONLY strict `YYYY-MM`; the existing
  transactions filter keeps accepting bare 1–12. A one-shot implementer must not port that
  leniency (T03 learned this exact seam); acceptance leg 6 pins both directions.
- **E7 — re-price is read-time:** after acceptance leg 8, DELETE + re-POST is priced at
  `"3.75"`; the stored row's `forbrugt_kwh` never changes; `POST /api/seed/reset` restores
  `"2.50"`.
- **E8 — nummer uniqueness is byte-exact:** `"P1"` and `"p1"` are two different stolpar
  (both 201); a number-shaped string `"1"` is legal; `nummer` is stored verbatim (no trim),
  but `" "` (whitespace-only) is the 422.

## Worked example (hand-verified; the arithmetic every money claim is checked against)

Fresh seed → create stolpe 1 (`P1`, enhet_id null) and stolpe 2 (`P2`, enhet_id 1);
price stays the default `"2.50"`. Sessions (all 2026-02):

| # | stolpe | enhet | start → slut | forbrugt_kwh | product (exact IEEE double) | round(·,2) | note |
|---|---|---|---|---|---|---|---|
| S1 | 1 | 1 (1/1) | 2026-02-01T18:00 → 2026-02-01T20:00 | "0.75" | 0.75 × 2.50 = 1.875 (EXACT tie: 1.875 = 15/8, dyadic) | **1.88** | half-EVEN: 7 is odd → up to even 8 (half-up agrees) |
| S2 | 1 | 1 (1/1) | 2026-02-01T20:00 → 2026-02-02T06:30 | "12.00" | 12.00 × 2.50 = 30.0 (exact) | **30.0** | start == S1 slut → adjacency, 201 not 409 |
| S3 | 2 | 2 (1/2) | 2026-02-03T08:15 → 2026-02-03T16:45 | "1.25" | 1.25 × 2.50 = 3.125 (EXACT tie: 3.125 = 25/8) | **3.12** | half-EVEN: 3.12|5 ties, 12 is even → DOWN — a half-up implementation gives 3.13 and FAILS |

Both ties are exactly representable (dyadic rationals), so any Python implementation hits
the true tie and `round()` resolves it by parity — no float noise rescues or ruins either
side. Group totals (each session already öre-rounded):

| Read | Expected (values verified in IEEE doubles) |
|---|---|
| GET statistik 2026-02 enheter | `[{"enhet_id":1,"beteckning":"1/1","antal_sessioner":2,"forbrukt_kwh":"12.75","kostnad_kr":31.88}, {"enhet_id":2,"beteckning":"1/2","antal_sessioner":1,"forbrukt_kwh":"1.25","kostnad_kr":3.12}]` |
| GET statistik 2026-02 totalt | `{"antal_sessioner":3,"forbrukt_kwh":"14.00","kostnad_kr":35.0}` |
| re-price `"3.75"` → sessions | 0.75×3.75 = 2.8125 (3rd decimal 2 → 2.81, no tie); 12.00×3.75 = 45.0; 1.25×3.75 = 4.6875 (7 rounds up) → 4.69 |
| re-price → statistik | enhet 1: 47.81; enhet 2: 4.69; totalt: 52.5 |
| after DELETE S3 (leg 9) | enheter = [enhet 1 only]; totalt 2 / "12.75" / 47.81 (at price "3.75") |

`1.88 + 30.0 → round(.,2) = 31.88`; `31.88 + 3.12 = 35.0`; `2.81 + 45.0 = 47.81`;
`2.81 + 45.0 + 4.69 = 52.5` — all verified against IEEE-754 doubles (Python 3).

## Definition of PASS_TO_PASS

Studied before writing this ticket (read-only, clone HEAD `9a9402f`): `README.md`,
`docs/ARCHITECTURE.md`, `app/main.py`, `app/server.py`, `app/db.py`, `app/domain.py`,
`app/r_tx.py`, `app/r_units.py`, `app/r_redovisning.py`, `web/js/router.js`, `web/js/ui.js`,
and the existing test files `tests/conftest.py`, `tests/test_api.py`,
`tests/test_cache_headers.py`, `tests/test_demo_guard.py`, `tests/test_door.py`,
`tests/test_granskning.py`, `tests/test_kalkyl.py`, `tests/test_kalkyl_seed.py`,
`tests/test_publish_gate.py`.

Required green after the change, with NO modification to the listed existing test files'
assertions (new T13 tests may be ADDED as new files only):

1. `python -m pytest tests/ -q` — every existing test file above passes unchanged.
2. Every existing route keeps its documented `docs/ARCHITECTURE.md` contract: `/api/units`
   CRUD (incl. the DELETE 409 check counting ONLY rights/transactions), `/api/members`,
   `/api/rights`, `/api/transactions` CRUD + filters + `/bulk-avgift`, `/api/kalkyl`,
   `/api/granskning`, `/api/redovisning/*`, `/api/bokslut`, `/api/import/transactions.csv`,
   `/api/assumptions` (GET+PUT), `/api/seed/reset` — response shapes, status codes and
   Swedish messages byte-identical.
3. Door-gate (both postures) and demo write-guard behavior unchanged; the new
   `/api/laddning/*` mutations inherit both as wired in `app/main.py`.
4. The seven existing SPA tabs keep exact labels, hashes and relative order; the new tab
   is appended last; `ui.js`/`years.js` helpers reused, not forked.
5. `docs/ARCHITECTURE.md` is EXTENDED (new router row + new API rows); an extension is
   required doc hygiene, a rewrite of pinned rows is not.

## Data and seed hooks

- Seed is UNCHANGED (36 units, 10 members, tx 2023–2025, bokslut 2023+2024, assumptions
  row, " (demo)" suffixes). The three laddning tables start EMPTY: the first GET of each
  new endpoint is the natural empty-state assertion.
- Test isolation hooks are the existing ones: `BOSTADSRATT_DB` to a scratch file per test
  module, `tests/conftest.py` collection posture for the door/guard import condition,
  `/api/seed/reset` (extended per FR-8). No new seed rows, no new seed parameters, no
  clock patching: `statistik?manad=` fixes the month by query, and the server clock never
  enters a computed value (the UI default month is the only wall-clock touchpoint, FR-9).
- Everything else is built through the API; the Worked example above IS the canonical
  scenario (copy-pasteable bodies are in Acceptance legs 2–9).

## Absence-proof

`git grep -il <term>` over the clone (all tracked files, HEAD `9a9402f`, clean tree)
returned ZERO files for each feature term; exit 1 with no output IS the empty result.
Executed 2026-12-18 from this checkout:

```
$ git grep -il laddstolpe     # zero (exit 1)
$ git grep -il laddstolpar    # zero (exit 1)
$ git grep -il laddningssession  # zero (exit 1)
$ git grep -il laddstatistik  # zero (exit 1)
$ git grep -il laddpris       # zero (exit 1)
```

Recorded, not suppressed: the looser substring `ladd` hits ONLY incidental Swedish UI
prose — the `Laddar…` loading label (`web/js/ui.js`) and comments
(`web/js/views/ekonomi.js`) — none of them the feature's name, register or copy; the
feature term itself (`laddning` as a feature word) has zero hits.
