# T09 — Möten och protokoll (meeting-minutes register + "överblivna" leftover-points query)

Task spec for the BRF Syrsan admin app (FastAPI + stdlib sqlite3 backend in `app/`, vanilla
ES-module SPA in `web/`, pytest suite in `tests/`). Authored against the read-only clone at
HEAD `9a9402f`. This ticket EXTENDS the existing app and leaves every existing surface
untouched. This file pins the product contract: API paths/shapes, status codes, Swedish
strings (byte-exact) and UI strings are binding; internal storage design is the builder's
choice beyond the DDL floor in FR-1. Swedish UI/error strings are verbatim; everything else
is English. Length note: a task spec enumerates its whole acceptance contract, so it exceeds
the 150-line report norm.

One-shot implementers WITHOUT repo access: §Context below carries verbatim excerpts of every
existing surface this task touches. Nothing else from the codebase is needed; nothing above
this line changes the existing contract.

## User story

The board of BRF Syrsan meets, takes minutes, and assigns action points with an owner
(a member) and often a due date. Today the admin app has no concept of a meeting: the
minutes and the "what did we decide / what is still open?" question live in paper binders.

As a board member I want a Swedish view "Möten och protokoll" where I register meetings
(date, subject, planerad/avholden), write the protocol points under each meeting (rubrik,
ansvarig, optional förfallen date), mark each point godkänd or förkastad once the meeting
has been held, and before the next meeting see every point that is STILL without a decision
from earlier meetings ("överblivna före mötet") — so nothing silently falls between
meetings again.

## §Context — the existing app (verbatim excerpts; none of this is re-specified or changed)

Everything quoted here is the CURRENT contract at HEAD `9a9402f`; the existing test files
listed in PASS_TO_PASS pin it. Implementations must not alter any quoted surface.

### C-1 — Boot / run / isolation contract (stated as T03/T04 state it)

- Server entry: `python app/server.py` run from the repo root; binds `0.0.0.0:$PORT`
  (`PORT` env, clone default **8651**) on loopback under the harness. The ASGI target is
  equivalently `app.server:app` — `app/server.py` puts the repo root on `sys.path` and
  exposes the `app` from `app/main.py` (uvicorn-compatible).
- DB file: env `BOSTADSRATT_DB` (else `bostadsratt.db` at the repo root; created + auto-
  seeded on first connect unless `PUBLISH_MODE=1`).
- Pytest posture (existing `tests/conftest.py`, verbatim essence): `fastapi.testclient.
  TestClient` on `app.main:app`, isolated `BOSTADSRATT_DB` scratch file per test module
  (the existing `tests/test_api.py` pattern under `.tmp/`); `SYRSAN_DOOR_TOKEN` is set at
  collection time and popped at `pytest_collection_finish` — the ARMED import posture is
  what skips the `DemoWriteGuard` token bucket (10 writes/300 s, installed only when the
  door env is UNSET) that would otherwise false-red a suite doing many mutations.
  `PUBLISH_MODE` unset → `POST /api/seed/reset` answers `200`.
- Dev seed/reset route (the idiom the suite uses to restore the demo dataset):
  `POST /api/seed/reset` → `200 {"ok": true}`; under `PUBLISH_MODE=1` → `403
  {"ok": false, "fel": "seed/reset är avstängt när PUBLISH_MODE=1 — endast verklig data
  publiceras"}` (byte-exact; T09 does not change this route's contract, only what it
  wipes — see FR-10).

### C-2 — Error shape and the app's TWO 422 idioms

`docs/ARCHITECTURE.md` (pinned): "Errors: FastAPI default shape `{"detail": str}`
(404/400/422)." The live app raises business errors as `HTTPException(status, "svensk
text")` (detail = a Swedish string), e.g. `r_tx.py` verbatim:

```python
raise HTTPException(422, "manad måste vara YYYY-MM eller ett månadsnummer 1–12")
raise HTTPException(404, "transaktion finns inte")
raise HTTPException(409, f"avgift för {body.manad} är redan bokfört")
```

Some existing request models instead fail in pydantic (e.g. `BulkIn.manad` with
`Field(pattern=...)`, `TxIn.datum` via `field_validator`), which yields FastAPI's AUTOMATIC
validation 422 with `{"detail": [ ... ]}` (detail = a list). Both shapes exist today; the
front-end `web/js/api.js` maps both to human Swedish and "raw JSON is never shown".
**T09 pins its new endpoints to the manual-string idiom**: every validation error named in
the endpoint table below is a raised `HTTPException` with a Swedish string detail. A JSON
field of the wrong TYPE (e.g. `"datum": 5`) hits the automatic 422 list shape — the sealed
suite pins STATUS only for that case.

### C-3 — Date validation, as the app validates dates TODAY

The app's strict date check is `app/r_tx.py` verbatim (`r_import.py` imports and reuses it):

```python
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

def is_valid_iso_date(s: str) -> bool:
    """Strict ISO YYYY-MM-DD: correct shape AND a real calendar date (2024-13-45 -> False)."""
    if not s or not _DATE_RE.match(s):
        return False
    try:
        _dt.date.fromisoformat(s)
        return True
    except ValueError:
        return False
```

(`app/domain.py` is PURE domain math and contains NO date validation — it only compares
`YYYY-MM-DD` strings lexicographically; the validator lives in `r_tx.py`.) T09's date
fields (`datum`, `forfallen`, `as_of`) reuse EXACTLY this semantics — shape + real
calendar date (`2026-02-30` is invalid) — and the byte-pinned messages below, which follow
the app's phrasing `"datum måste vara ett giltigt ISO-datum (YYYY-MM-DD)"`.

### C-4 — DB idiom (`app/db.py`, verbatim essence)

Schema lives in one `SCHEMA` string of `CREATE TABLE IF NOT EXISTS` statements executed by
`get_conn()`; every connection sets `PRAGMA foreign_keys=ON`:

```python
def get_conn():
    path = db_path()                       # env BOSTADSRATT_DB else repo-root bostadsratt.db
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")  # FKs are ENFORCED on every connection
    ...
```

Rows are returned as plain dicts via `db.rows(conn, sql, params)` → `[dict(r) ...]`. The
dev reset is `db.reset(conn)` which loops a fixed wipe list and re-seeds:

```python
for t in ("transactions", "rights", "members", "units", "bokslut", "assumptions"):
    conn.execute(f"DELETE FROM {t}")
seed(conn)
```

FR-10 pins that T09's tables are added to this wipe (via the list or equivalent) so
`POST /api/seed/reset` leaves zero meeting rows.

### C-5 — CRUD route idiom (`app/r_members.py`, `app/r_tx.py`, verbatim essence)

- List GETs return the envelope `{"items": [...]}` (ARCHITECTURE.md: "list GETs return
  `{"items": [...]}`"); `GET /api/transactions` orders `ORDER BY datum, id` (ascending).
- Not-found is a 404 with a lowercase Swedish string: `"medlem finns inte"`,
  `"transaktion finns inte"`, `"rättighet finns inte"`.
- Reference-guarded delete: `DELETE /api/members/{mid}` → `409 "medlemmen refereras av
  rättighet"` when a `rights` row references it (its ONLY reference check is `rights` —
  T09 must NOT widen it, see Non-goals); `DELETE /api/units/{id}` likewise 409s while
  rights/transactions reference the unit. Unknown id → 404.
- PUT = full-row replace returning the updated row; DELETE success = 204 (empty body).
- FK discipline: routes pre-check FK targets and raise a clean 404/400 BEFORE the write
  (e.g. `_check_unit` → `HTTPException(400, "enhets-id finns inte")`), so sqlite's FK
  error never surfaces raw.

### C-6 — Seed facts the worked example needs (`app/db.py`)

The seed is UNCHANGED by T09. It creates 36 units (`beteckning "v/i"`, floors 1–6 × 1–6),
and exactly **10 members, ids 1–10 in this order** (full name = `fornamn` + single space +
`efternamn`): 1 Anna Lindqvist, 2 Erik Nilsson, 3 Maria Johansson, 4 Karl Eriksson,
5 Sofia Andersson, 6 Lars Persson, 7 Ingrid Svensson, 8 Oskar Gustafsson, 9 Elsa Olsson,
10 Nils Larsson. No meeting/protocol rows exist in the seed — T09's tables start EMPTY on a
fresh seed. `POST /api/members` validates only presence (`fornamn`, `efternamn`,
`inflyttad_date` required, ISO NOT validated) and accepts duplicate names.

### C-7 — SPA idiom (`web/`)

`web/index.html` loads the SPA as `<script type="module" src="./js/router.js">` (RELATIVE).
`web/js/router.js` holds the nav registry, verbatim:

```javascript
const ROUTES = [
  { hash: 'oversikt', label: 'Översikt', render: renderOversikt },
  { hash: 'enheter', label: 'Lägenheter', render: renderEnheter },
  { hash: 'medlemmar', label: 'Medlemmar', render: renderMedlemmar },
  { hash: 'ekonomi', label: 'Ekonomi', render: renderEkonomi },
  { hash: 'kalkyl', label: 'Kalkyl', render: renderKalkyl },
  { hash: 'granskning', label: 'Granskning', render: renderGranskning },
  { hash: 'arsredovisning', label: 'Årsredovisning', render: renderRedovisning },
];
```

Tabs are built from `ROUTES`; unknown hash renders the pinned "Sidan hittades inte" view.
ARCHITECTURE.md filename rule: one view = one file under `web/js/views/`, ascii filenames
(`lahgenheter.js` forbidden), `export function render(el, params)`. Shared helpers are
REUSED, never forked: `web/js/api.js` `api()`/`list()` (throws `Error` with human Swedish —
raw JSON never shown), `web/js/ui.js` `el`, `toast`, and the empty state

```javascript
export function emptyState({ title, desc, ctaLabel, onCta }) {
  return el('div', { class: 'empty-state' }, el('p', { class: 'empty-title', text: title }), ...)
}
```

Status chips reuse the existing classes `.badge`, `.badge-ok`, `.badge-warn`
(`web/css/app.css`). Dates display via `fmtDate` (`ui.js`, sv-SE).

## Functional requirements

### FR-1 — Two new tables, the app's SCHEMA idiom, FK rules stated

The feature owns exactly two tables, appended to `SCHEMA` in `app/db.py` (names ascii like
every existing table; Swedish VALUES are stored as-is in TEXT — the app already stores
Swedish literals, e.g. `"Fasadrenovering — slutbetalning (demo)"`):

```sql
CREATE TABLE IF NOT EXISTS motes (
  id INTEGER PRIMARY KEY, datum TEXT NOT NULL, amne TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('planerad','avholden'))
);
CREATE TABLE IF NOT EXISTS punkter (
  id INTEGER PRIMARY KEY, mote_id INTEGER NOT NULL REFERENCES motes(id),
  rubrik TEXT NOT NULL, ansvarig TEXT, forfallen TEXT,
  beslut TEXT CHECK (beslut IN ('godkänd','förkastad'))
);
```

FK reality (must be respected, not rediscovered): `PRAGMA foreign_keys=ON` is set on every
connection (§C-4), so (a) inserting a punkt for a nonexistent meeting fails at sqlite level
— the endpoint 404s BEFORE the insert instead (§C-5 idiom); (b) deleting a meeting that
still has punkt rows succeeds ONLY if the FK is declared `ON DELETE CASCADE` or the router
deletes the punkter first — a plain `DELETE FROM motes` with children under the enforced FK
raises `sqlite3.IntegrityError` (→ unhandled 500). The contract is the OBSERVABLE
behavior of FR-5 (a deleted meeting leaves NO punkt anywhere); the mechanism is the
builder's choice. `ansvarig` is a NAME SNAPSHOT (text), deliberately NOT a foreign key to
`members` (see clarifications Q3/Q5).

### FR-2 — Meetings: create

`POST /api/motes` body `{"datum": "YYYY-MM-DD", "amne": str, "status"?: "planerad"|"avholden"}`.
`status` optional, default `"planerad"`. Validation, in this order (first failure answers):
`datum` strict-ISO (§C-3) else 422 `"datum måste vara ett giltigt ISO-datum (YYYY-MM-DD)"`;
`amne` empty or whitespace-only (after trim) else 422 `"amne får inte vara tomt"` (stored
value is the trimmed string); `status` outside the enum else 422 `"status måste vara
planerad eller avholden"`. Success `201` with the full row
`{"id": <int>, "datum": "YYYY-MM-DD", "amne": <str>, "status": <str>}`.
Two meetings on the SAME datum are legal (no unique constraint; ordering key FR-3).

### FR-3 — Meetings: read

- `GET /api/motes` → `200 {"items": [<row>...]}` sorted by `(datum, id)` ASCENDING (the
  existing `ORDER BY datum, id` direction, §C-5). Empty register → `200 {"items": []}`.
- `GET /api/motes/{mote_id}` → `200 <row>`; unknown id → `404 "mötet finns inte"`.

### FR-4 — Meetings: update (full row)

`PUT /api/motes/{mote_id}` body `{"datum", "amne", "status"}` — all required; same
validation and messages as FR-2; unknown id → `404 "mötet finns inte"`; success `200` with
the updated row. Status may move BOTH ways (`planerad` ↔ `avholden`): `avholden →
planerad` is the pinned escape hatch for a wrong mark (FR-5); punkt `beslut` markers
survive the flip (clarifications Q9).

### FR-5 — Meetings: delete (pinned semantics)

`DELETE /api/motes/{mote_id}`:
- unknown id → `404 "mötet finns inte"`;
- `status == "avholden"` → `409 "avhållet möte kan inte raderas"` (the held meeting's
  minutes are the association's record; the recovery path is FR-4's flip back to
  `planerad`, then delete);
- `status == "planerad"` → `204`, and the meeting's punkter are gone with it: no punkt of
  that meeting may appear in ANY later response (list, beslut, överblivna).

### FR-6 — Protocol points: create

`POST /api/motes/{mote_id}/punkter` body `{"rubrik": str, "ansvarig"?: str, "forfallen"?:
"YYYY-MM-DD"}`. Unknown meeting → `404 "mötet finns inte"`. Validation, in this order:
`rubrik` empty/whitespace-only → 422 `"rubrik får inte vara tom"` (stored trimmed);
`ansvarig` (present) must resolve to EXACTLY ONE existing member: compare
`casefold()` of the trimmed input against `casefold()` of `fornamn || ' ' || efternamn`;
no match → 422 `"ansvarig måste vara en befintlig medlem"`; more than one match → 422
`"ansvarig är tvetydig — flera medlemmar har samma namn"`; the STORED value is the member's
canonical full name (the DB's `fornamn || ' ' || efternamn`), not the submitted casing;
`forfallen` (present) strict-ISO (§C-3) else 422 `"forfallen måste vara ett giltigt
ISO-datum (YYYY-MM-DD)"`. `forfallen` earlier than the meeting's `datum` is legal (no
cross-field rule). Points may be created under a meeting of EITHER status (protocols are
typed up after the meeting; the decision gate is FR-8, not the write). Success `201` with
`{"id": <int>, "mote_id": <int>, "rubrik": <str>, "ansvarig": <str|null>, "forfallen":
<str|null>, "beslut": <str|null>}` — a brand-new punkt ALWAYS has `beslut: null`.

### FR-7 — Protocol points: read, edit, delete

- `GET /api/motes/{mote_id}/punkter` → `200 {"items": [<punkt row>...]}` sorted by `id`
  ASCENDING; unknown meeting → `404 "mötet finns inte"`.
- `PUT /api/motes/{mote_id}/punkter/{punkt_id}` body `{"rubrik", "ansvarig"?, "forfallen"?}`
  — same validation as FR-6 (same order, same messages). The punkt must belong to the
  `{mote_id}` in the path; otherwise → `404 "punkten finns inte"`. The `beslut` column is
  NEVER touched by PUT: a body that carries a `beslut` key must not change or set it
  (extra keys ignored). Success `200` with the updated row (its current `beslut` included).
- `DELETE /api/motes/{mote_id}/punkter/{punkt_id}` → `204` (a punkt may be deleted
  whatever its meeting's status and even when decided — the pinned correction path for a
  wrongly decided point, clarifications Q8); unknown/scoped-mismatch → `404 "punkten finns
  inte"`.

### FR-8 — Decision marker (beslut): set once, only under a held meeting

`POST /api/motes/{mote_id}/punkter/{punkt_id}/beslut` body `{"beslut": "godkänd"|"förkastad"}`
(UTF-8 exactly; ascii spellings are NOT accepted). Resolution order: meeting unknown →
`404 "mötet finns inte"`; punkt unknown/scoped-mismatch → `404 "punkten finns inte"`;
`beslut` value outside the enum → `422 "beslut måste vara godkänd eller förkastad"`;
meeting `status == "planerad"` → `409 "beslut kan bara fattas i ett avhållet möte"`;
punkt already has a `beslut` → `409 "punkten är redan beslutad"` (the marker is one-way;
re-setting it is never silent idempotence). Success `200` with the updated punkt row
(`beslut` now `"godkänd"`/`"förkastad"`).

### FR-9 — GET /api/motes/overblivna — points still without a decision, as of a date

`GET /api/motes/overblivna?as_of=YYYY-MM-DD` → `200`

```json
{"as_of": "YYYY-MM-DD",
 "punkter": [ {"id": 3, "mote_id": 2, "rubrik": "...", "ansvarig": "Anna Lindqvist",
               "forfallen": null, "beslut": null,
               "mote_datum": "2026-03-05", "mote_amne": "Ordinarie stämma",
               "mote_status": "planerad"} ]}
```

- Selection: every punkt with `beslut IS NULL` whose meeting has `datum` STRICTLY EARLIER
  than `as_of`. Meetings of EITHER status count (a meeting that should have been held but
  is still `planerad` is exactly what "left-over" surfaces). `as_of` equals to a meeting's
  datum EXCLUDES that meeting's punkter — the meeting on that day is the meeting in
  question, its points are its agenda, not leftovers.
- `as_of` optional: omitted → the server's current date (`date.today()`, plain ISO, the
  app's no-timezone convention). Present but not strict-ISO (§C-3) → 422 `"as_of måste
  vara ett giltigt ISO-datum (YYYY-MM-DD)"`. Response echoes the EFFECTIVE date in
  `as_of`.
- Order: by `(mote_datum, punkt id)` ASCENDING. Empty result → `200 {"as_of": "...",
  "punkter": []}` (a state, never a 404).
- Routing pin: `GET /api/motes/overblivna` is a STATIC path sharing the prefix with
  `GET /api/motes/{mote_id}` — declare it BEFORE the `{mote_id}` route in the router
  (FastAPI matches in declaration order; registered after, `/api/motes/overblivna` dies
  on the int path parameter with an automatic 422 instead of answering).

### FR-10 — Persistence, restart and dev reset

Rows persist in the app's SQLite DB (`BOSTADSRATT_DB`) across server restarts.
`POST /api/seed/reset` (existing dev route, §C-1) ALSO wipes `punkter` and `motes` (delete
children before parents under the enforced FK, §C-4/FR-1), so after a reset `GET
/api/motes` is `{"items": []}` and `GET /api/motes/overblivna?as_of=...` is
`{"as_of": "...", "punkter": []}`; its response shape, the 403-under-`PUBLISH_MODE=1`
posture and the re-seeded demo dataset are otherwise unchanged.

### FR-11 — New SPA view "Möten och protokoll"

- Nav tab with the EXACT label `Möten och protokoll`, hash route `#/moten`, rendered by a
  new ascii-named module `web/js/views/moten.js` (ARCHITECTURE filename rule). The route is
  APPENDED at the end of `ROUTES` (after `arsredovisning`); the seven existing tabs keep
  their exact labels, hashes and order; unknown-route behavior is unchanged (§C-7).
- The view shows: heading `Möten och protokoll`; a create-meeting section with button
  `Boka möte` (fields Datum, Ämne); the meeting list with status chips labelled `Planerad`
  / `Avholden` (reuse `.badge` classes) and a `Markera som avhållet` action on `planerad`
  rows; per selected meeting a punkt section (button `Ny punkt`; columns Rubrik, Ansvarig,
  Förfallen via `fmtDate`, Beslut) with decision buttons `Godkänn` and `Förkasta` on points
  without a decision (hidden once decided; decided rows show `Godkänd` / `Förkastad`); and
  a section titled `Överblivna punkter` fed by FR-9. With zero meetings the view renders
  the `.empty-state` with title `Inga möten har bokats`.
- API errors surface via the existing `api.js` discipline (Swedish message in the standard
  error banner, raw JSON never shown). Money/date formatting reuses `ui.js` helpers; no
  helper is forked.

### FR-12 — Docs stay true

`docs/ARCHITECTURE.md` is EXTENDED: one new router-module row and the FR-2…FR-9 endpoint
rows in its pinned API table. No existing documented row changes.

## Endpoint table (all new; errors are `{"detail": <swedish string>}` unless marked auto)

| Method + path | Body | Success | Failures (status + byte-exact detail) |
|---|---|---|---|
| POST `/api/motes` | `{datum, amne, status?}` (status default `"planerad"`) | 201 row | 422 `"datum måste vara ett giltigt ISO-datum (YYYY-MM-DD)"` · 422 `"amne får inte vara tomt"` · 422 `"status måste vara planerad eller avholden"` |
| GET `/api/motes` | — | 200 `{"items":[rows]}` `(datum,id)` asc | — |
| GET `/api/motes/overblivna?as_of=` | — | 200 `{as_of, punkter[]}` `(mote_datum,id)` asc | 422 `"as_of måste vara ett giltigt ISO-datum (YYYY-MM-DD)"` |
| GET `/api/motes/{mote_id}` | — | 200 row | 404 `"mötet finns inte"` |
| PUT `/api/motes/{mote_id}` | `{datum, amne, status}` | 200 row | 404 `"mötet finns inte"` + the three POST 422s |
| DELETE `/api/motes/{mote_id}` | — | 204 (punkter go too) | 404 `"mötet finns inte"` · 409 `"avhållet möte kan inte raderas"` |
| GET `/api/motes/{mote_id}/punkter` | — | 200 `{"items":[rows]}` id asc | 404 `"mötet finns inte"` |
| POST `/api/motes/{mote_id}/punkter` | `{rubrik, ansvarig?, forfallen?}` | 201 punkt row, `beslut: null` | 404 `"mötet finns inte"` · 422 `"rubrik får inte vara tom"` · 422 `"ansvarig måste vara en befintlig medlem"` · 422 `"ansvarig är tvetydig — flera medlemmar har samma namn"` · 422 `"forfallen måste vara ett giltigt ISO-datum (YYYY-MM-DD)"` |
| PUT `/api/motes/{mote_id}/punkter/{punkt_id}` | `{rubrik, ansvarig?, forfallen?}` | 200 row (beslut untouched) | 404 `"punkten finns inte"` + the punkt 422s |
| DELETE `/api/motes/{mote_id}/punkter/{punkt_id}` | — | 204 | 404 `"punkten finns inte"` |
| POST `/api/motes/{mote_id}/punkter/{punkt_id}/beslut` | `{"beslut": "godkänd" \| "förkastad"}` | 200 row | 404 `"mötet finns inte"` · 404 `"punkten finns inte"` · 422 `"beslut måste vara godkänd eller förkastad"` · 409 `"beslut kan bara fattas i ett avhållet möte"` · 409 `"punkten är redan beslutad"` |

Non-integer path ids and wrong-type JSON fields produce FastAPI's automatic 422 (list
detail, §C-2); STATUS pinned only.

## Worked example (hand-verified against the seed at HEAD `9a9402f`; fresh `BOSTADSRATT_DB` per scenario)

1. `POST /api/motes {"datum":"2026-02-10","amne":"Extra stämma"}` → `201
   {"id":1,"datum":"2026-02-10","amne":"Extra stämma","status":"planerad"}` (status
   defaulted; seed has no mötes rows).
2. `POST /api/motes/1/punkter {"rubrik":"Byte av porttelefon","ansvarig":"erik nilsson",
   "forfallen":"2026-03-15"}` → `201 {"id":1,"mote_id":1,"rubrik":"Byte av porttelefon",
   "ansvarig":"Erik Nilsson","forfallen":"2026-03-15","beslut":null}` (casefold match to
   seed member id 2; canonical name stored).
3. `POST /api/motes/1/punkter {"rubrik":"Granskning av överenskommelse med förvaltare"}`
   → `201 {"id":2,"mote_id":1,"rubrik":"Granskning av överenskommelse med förvaltare",
   "ansvarig":null,"forfallen":null,"beslut":null}`.
4. `GET /api/motes/1/punkter` → 200, items `[row1,row2]` (id asc).
5. `POST /api/motes/1/punkter/1/beslut {"beslut":"godkänd"}` → `409 "beslut kan bara
   fattas i ett avhållet möte"` (meeting still planerad).
6. `PUT /api/motes/1 {"datum":"2026-02-10","amne":"Extra stämma","status":"avholden"}`
   → `200` row with `"status":"avholden"`.
7. `POST /api/motes/1/punkter/1/beslut {"beslut":"godkänd"}` → `200` row1,
   `"beslut":"godkänd"`.
8. `POST /api/motes/1/punkter/2/beslut {"beslut":"förkastad"}` → `200` row2,
   `"beslut":"förkastad"`.
9. `POST /api/motes/1/punkter/1/beslut {"beslut":"förkastad"}` → `409 "punkten är redan
   beslutad"`.
10. `POST /api/motes {"datum":"2026-03-05","amne":"Ordinarie stämma"}` → 201 id 2
    (`planerad`); `POST /api/motes/2/punkter {"rubrik":"Budget 2027","ansvarig":"Anna
    Lindqvist"}` → 201 id 3 (`beslut: null`).
11. `GET /api/motes/overblivna?as_of=2026-03-05` → `200 {"as_of":"2026-03-05",
    "punkter":[]}` — meeting 1 precedes as_of but both its punkter are decided; meeting 2
    falls EXACTLY on as_of and is excluded (strict `<`).
12. `GET /api/motes/overblivna?as_of=2026-06-01` → 200 with exactly one item:
    `{"id":3,"mote_id":2,"rubrik":"Budget 2027","ansvarig":"Anna Lindqvist",
    "forfallen":null,"beslut":null,"mote_datum":"2026-03-05","mote_amne":"Ordinarie
    stämma","mote_status":"planerad"}`.
13. `DELETE /api/motes/1` → `409 "avhållet möte kan inte raderas"`.
14. `DELETE /api/motes/2` → `204`; then `GET /api/motes/2` → `404 "mötet finns inte"`,
    `GET /api/motes/overblivna?as_of=2026-06-01` → `{"as_of":"2026-06-01","punkter":[]}`
    (punkt 3 deleted with its planerad meeting — no dangling row).
15. Negative batch: punkt to meeting 999 → `404 "mötet finns inte"`; `ansvarig:"Okänd
    Person"` → `422 "ansvarig måste vara en befintlig medlem"`; meeting `datum:"2026-02-30"`
    → `422 "datum måste vara ett giltigt ISO-datum (YYYY-MM-DD)"` (fromisoformat rejects
    Feb 30, §C-3); `GET /api/motes/overblivna?as_of=2026-13-01` → `422` with the `as_of`
    message.

## Non-goals

- No changes to any existing endpoint contract, table, seed row, the door-gate, or the demo
  write-guard — every existing response shape, status code and Swedish message stays
  byte-identical, and `DELETE /api/members/{id}` does NOT gain a punkter reference check
  (FR-1's name-snapshot is precisely what makes that unnecessary).
- No attendee lists, juster/närvarolistor, kallelser, voting counts, or secunda/originalet
  workflow — a punkt is a line item with one owner and one decision marker.
- No reminder/e-post/SMS mechanisms; `forfallen` is data on the row, nothing fires it.
- No decision history: `beslut` is one-way set-once (FR-8); no audit log, no revisions.
- No meeting-number scheme, no protocol PDF/export, no search — the read paths are exactly
  FR-3/FR-7/FR-9.
- No multi-association support, no time fields (dates are plain ISO strings; the app does
  no clock/timezone conversion anywhere).

## Acceptance surface

All checks run like the existing suite: `pytest` with `fastapi.testclient.TestClient` on an
isolated `BOSTADSRATT_DB` scratch file, plus content assertions on the served SPA files.

1. Fresh seed: `GET /api/motes` → 200 `{"items": []}`; `GET /api/motes/overblivna?
   as_of=2026-06-01` → `{"as_of":"2026-06-01","punkter":[]}`; `GET /api/motes/1` → 404
   with the exact detail.
2. Worked-example steps 1–15 pass EXACTLY as written (byte-exact JSON and messages).
3. Create-meeting negatives: `amne` `""` and `"   "` → 422 rubrik-free message
   `"amne får inte vara tomt"`; `datum` `"20260210"`, `"2026-2-10"`, `"2025-02-29"`
   (2025 is NOT a leap year), `""` → the datum 422; `status:"inställt"` → the status 422.
   Omitted `status` defaults `"planerad"`. Two meetings with identical `datum` both 201;
   `GET /api/motes` order is `(datum, id)` — construct a third meeting out of insertion
   order to prove `datum` sorts before `id`.
4. Punkt creation: casefold/trim match (`"  ERIK NILSSON "` → `"Erik Nilsson"`); unknown
   ansvarig → its 422; create a second member named Erik Nilsson via the existing
   `POST /api/members` (dupes accepted, §C-6), then `ansvarig:"Erik Nilsson"` → the
   tvetydig 422; `forfallen` `"2026-06-31"` → its 422; punkt creation under an AVHOLDEN
   meeting → 201 (protocols are written after the meeting).
5. Punkt PUT/DELETE semantics: PUT cannot set or change `beslut` (payload carrying the key
   leaves the row's decision untouched); PUT of a scoped-mismatch punkt id (correct row,
   wrong meeting path) → 404; DELETE of a DECIDED punkt under an avholden meeting → 204
   and it disappears from list + överblivna.
6. Beslut gates: on planerad → its 409; after PUT flip to avholden → 200; repeat → its
   409; value `"forkastad"` (ascii, no ö) → its 422; unknown meeting / unknown punkt /
   scoped-mismatch → the right one of the two 404 messages.
7. Överblivna: boundary (as_of == meeting datum excludes that meeting; the next day
   includes it); punkt decided AFTER being listed disappears from the next call;
   `planerad` meetings with passed datum DO contribute; omitted `as_of` = server today —
   prove with a meeting dated `"2020-01-01"` + open punkt included, and a meeting dated
   10 years ahead excluded; response `as_of` echoes the effective date in both forms.
8. Delete meeting: `planerad` → 204 AND its punkter are absent from `GET
   /api/motes/{id}/punkter` (meeting 404s) and from överblivna; `avholden` → its 409;
   escape hatch: PUT `avholden`→`planerad` (punkt `beslut` markers survive the flip —
   assert via a decided punkt's row before the delete) → DELETE 204.
9. Persistence + reset: a NEW `TestClient` on the same DB file shows the same state
   (HTTP-surface restart check); `POST /api/seed/reset` → 200 `{"ok": true}` → meetings
   and punkter gone (empty lists) while `GET /api/units` still shows the 36 seeded units.
10. SPA (content leg, no browser needed): `GET /js/views/moten.js` (served static) contains
    verbatim `Möten och protokoll`, `Planerad`, `Avholden`, `Boka möte`, `Ny punkt`,
    `Godkänn`, `Förkasta`, `Överblivna punkter`, `Inga möten har bokats`; `GET
    /js/router.js` contains the route hash `moten` and label `Möten och protokoll` in
    QUOTED contexts (comment-incidental strings excluded); the seven existing labels and
    hashes are all still present. Optional browser pass: tab reachable at `#/moten`, empty-
    state renders on a fresh DB, deciding a punkt flips its chip without reload.

## Edge cases and error behavior

- **E1 — as_of boundary is strict**: a meeting falling exactly on `as_of` is the meeting
  in question (its punkter are its agenda), never a leftover (FR-9, worked example 11).
- **E2 — decision on a planerad meeting → 409**: the board's order of operations is mark
  `avholden` first; no decision is ever recorded for a meeting the register still claims
  has not happened (FR-8, worked example 5).
- **E3 — deleting a held meeting → 409**; recovery is the status flip (FR-4/F-5), and
  after the flip the already-recorded `beslut` markers still exist until the punkt itself
  is deleted.
- **E4 — re-decision → 409, never silent idempotence** (two board members, one point);
  the correction path is delete punkt + re-add (clarifications Q8).
- **E5 — member churn does not corrupt minutes**: `ansvarig` is a frozen full-name
  snapshot; `DELETE /api/members/{id}` keeps its EXACT current contract (409 only for
  rights, §C-5) even when punkter cite the name; a deleted member's punkter keep reading
  with the old name.
- **E6 — duplicate member names**: seed has none, and the existing member POST accepts
  dupes, so the ambiguity rule is pinned (FR-6 tvetydig 422) rather than undefined.
- **E7 — empty states are states**: empty meeting list, empty punkt list, empty överblivna
  are all 200 with empty collections (never 404); the SPA renders the `.empty-state`.
- **E8 — malformed input**: `20260210`, `2026-2-10`, `2026-02-30`, `abc`, bare year as any
  date field; `as_of=2026-13-01`; status/beslut outside their enums; empty/whitespace-only
  `amne`/`rubrik`; non-integer path ids (automatic 422) — every named case answers with its
  pinned message (or 422 status for the automatic class), body shape §C-2.
- **E9 — deleted planerad meeting leaves ZERO dangling punkter anywhere** (FR-5; the FK
  reality of §FR-1 must be handled, not hit).
- **E10 — same-day meetings**: legal; `(datum, id)` total order keeps every list
  deterministic.

## Definition of PASS_TO_PASS

Studied before writing this ticket (read-only, clone HEAD `9a9402f`): `README.md`,
`docs/ARCHITECTURE.md`, `app/main.py`, `app/server.py`, `app/db.py`, `app/domain.py`,
`app/r_tx.py`, `app/r_members.py`, `app/r_units.py`, `app/r_import.py`, `web/index.html`,
`web/js/router.js`, `web/js/api.js`, `web/js/ui.js`, and the existing test files
`tests/conftest.py`, `tests/test_api.py`, `tests/test_cache_headers.py`,
`tests/test_demo_guard.py`, `tests/test_door.py`, `tests/test_granskning.py`,
`tests/test_kalkyl.py`, `tests/test_kalkyl_seed.py`, `tests/test_publish_gate.py`.

Required green after the change, with NO modification to the listed existing test files'
assertions:

1. `python -m pytest tests/ -q` — every existing test file above passes (new tests for T09
   may be ADDED as new files only).
2. Every existing route keeps its documented contract from the `docs/ARCHITECTURE.md` API
   table: `/api/units` CRUD, `/api/members`, `/api/rights`, `/api/transactions` CRUD +
   filters + `/bulk-avgift`, `/api/kalkyl`, `/api/granskning`, `/api/redovisning/*`,
   `/api/bokslut`, `/api/import/transactions.csv`, `/api/assumptions` (GET+PUT),
   `/api/seed/reset` (same shape; FR-10 only widens what it wipes).
3. Door-gate (token-set and open postures) and demo write-guard behavior unchanged; the new
   `/api/motes*` mutations respect both like every other route.
4. The seven existing SPA tabs keep exact labels, hashes and order (T09's tab appends);
   `years.js`, `ui.js` helpers and all existing views keep working unmodified (reuse, do
   not fork).
5. `docs/ARCHITECTURE.md` is EXTENDED (new router row + new API rows) — an extension is
   required doc hygiene; a rewrite of existing pinned rows is not.

## Data and seed hooks

- Seed dataset UNCHANGED (§C-6 lists the facts the worked example needs). `motes` and
  `punkter` start EMPTY on a fresh seed — the natural first assertion.
- No new seed rows, no new seed parameters. Members for `ansvarig` scenarios come from the
  seeded ten plus any created through the existing `POST /api/members`.
- Test isolation is the existing posture (§C-1): `BOSTADSRATT_DB` scratch file per module,
  `conftest.py` collection posture, `POST /api/seed/reset` to restore. `as_of` (FR-9) is
  the built-in determinism hook for the överblivna query — no clock patching needed except
  for the one "omitted as_of = server today" leg, which uses fixed past/future dates.

## Absence-proof

Feature terms run through `git grep -il <term>` over the clone at HEAD `9a9402f` (clean
tree), author-side re-verification 2026-12-18 — `git grep` exit 1 with no output = zero
hits. The four namespace terms the orchestrator pre-screened (F12) plus the rest of the
feature's vocabulary:

```
$ git grep -il "möten"      → 0 hits
$ git grep -il "protokoll"  → 0 hits
$ git grep -il "punkt"      → 0 hits   (also mötes/moten/mote: 0)
$ git grep -il "överblivna" → 0 hits   (also overblivna: 0)
$ git grep -il "ansvarig"   → 0 hits
$ git grep -il "planerad"   → 0 hits   (planerat_underhall is a different token)
$ git grep -il "avholden"   → 0 hits
$ git grep -il "förkastad"  → 0 hits
$ git grep -il "forfallen"  → 0 hits   (also förfallen: 0)
```

Three INCIDENTAL Swedish prose hits exist and are recorded honestly rather than claimed
zero — none pre-empts a name this task owns (no endpoint, field, table or enum uses them):

```
$ git grep -in "beslut"
web/js/views/granskning.js:173: ... text: `Totalt ${fmtNum(list.length)} anmärkningar.
  Kräv underlag hos förvaltaren innan beslut.` }),        ← prose noun in an analysis note
$ git grep -in "rubrik"
web/css/app.css:375: * tätare celler, mindre tabelltypsnitt, rubriker får brytas, ... */  ← CSS comment prose
$ git grep -in "godkänd"
web/js/api.js:97: 422: 'Inmatningen godkändes inte. Kontrollera fälten.',       ← substring of "godkändes"
```
