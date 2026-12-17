# T04 — Recurring monthly fee schedule + delinquency follow-up ("Uppföljning avgifter")

Task spec for the BRF Syrsan admin app (FastAPI + stdlib sqlite3 backend, vanilla ES-module SPA).
Authored against the read-only clone at HEAD `9a9402f`. This file pins the product contract:
API shapes, statuses, UI strings and error behavior are binding; internal storage design is the
builder's choice. Swedish UI strings are verbatim; everything else is English. Length note: a
task spec enumerates its whole acceptance contract, so it exceeds the 150-line report norm.

## User story

Every month every lägenhet in BRF Syrsan shall pay its avgift. Today the kassör can book the
month's income in one action (Ekonomi → "Boka avgifter"), and she can see all transactions — but
the system has no concept of who was supposed to pay what, when a payment was due, or who is
behind. Delinquency follow-up happens on paper, outside the system.

As the kassör I want a Swedish view "Uppföljning avgifter" where I pick a month and immediately
see, per unit, the expected amount and whether it is betald, förfallen or saknar — and where I can
mark a payment as received without ever booking the same money twice.

## Functional requirements

### FR-1 — Expected-fee records derived from each unit's fee amount
For a month M and a unit U, the expected fee amount is `round(areal_m2 × pris_per_m2, 2)` —
the same derivation the existing bulk booking uses — where `pris_per_m2` is the association's fee
rate for that month run (default 43.00, see FR-2). The amount, the unit's beteckning and the
effective due date are frozen into the expected record when it is created. The fee-schedule layer
is an independent ledger: it does not add columns to `units` or `transactions`.

### FR-2 — Explicit generation trigger (fixed semantics)
`POST /api/fees/generate?month=YYYY-MM` creates expected records for month M for every unit
currently registered, and returns `201 {"created": N, "existing": 0}`. Optional JSON body
`{"pris_per_m2": <number>?, "due_day": <int>?}`: `pris_per_m2` defaults to 43.00 and must be > 0
(else 422); `due_day` defaults to 26 and must be an integer 1–31 (else 422). No GET request ever
creates records — generation happens ONLY through this endpoint. Month must match
`^\\d{4}-(0[1-9]|1[0-2])$` (else 422) and must not be earlier than the feature start month
`2026-01` (else 404).

### FR-3 — Re-generation is idempotent and completes the set
Calling generate again for an already-generated month creates NO duplicate records and does NOT
rewrite existing records (frozen amounts and marks survive even if the body carries a different
rate); it only adds records for units registered since the last run. Response is `200` with
`{"created": <new-count>, "existing": <prior-count>}`. Example: generate 2026-03 (36 units) →
201 created:36; register a new unit; generate 2026-03 again → 200 created:1 existing:36; total
records for the month is exactly 37, one per unit.

### FR-4 — Expected-list endpoint
`GET /api/fees/expected?month=YYYY-MM` returns `200` with
`{"month": "YYYY-MM", "items": [...], "totals": {...}}`, `items` sorted by `unit_id` ascending,
each item exactly:
`{"unit_id": <int>, "beteckning": <str>, "amount": <number>, "due_day": "YYYY-MM-DD", "status": "betald" | "förfallen" | "saknar"}`
(`due_day` is the effective due date after the FR-6 clamp) and
`"totals": {"antal_enheter": int, "antal_betalda": int, "antal_forfallna": int, "antal_saknar": int, "forvantat_kr": number, "betald_kr": number, "forfallen_kr": number, "saknar_kr": number}`
where each `*_kr` totals the `amount` of the matching status group and `forvantat_kr` totals all
items. An optional `as_of=YYYY-MM-DD` query parameter fixes the day the statuses are evaluated
against (for board queries like "läget per den 28:e" and for deterministic tests); invalid
`as_of` → 422. Missing/invalid `month` → 422; month before feature start → 404; a valid month
with no generated records → 404.

### FR-5 — Status semantics and derivation order (per record, evaluated at read time)
Exactly one of the values applies, first match wins:
1. the record was manually marked paid (FR-7) → `betald`;
2. an avgift payment for that unit exists in the books: a transaction with `riktning="inflow"`,
   `kategori="avgift"`, `unit_id` equal to the record's unit, and `datum` inside month M →
   `betald`;
3. otherwise, evaluation date (default: the server's current date; `as_of` if given) is STRICTLY
   after the record's effective due date → `förfallen`;
4. otherwise → `saknar`.
On the due date itself an unpaid record is still `saknar`, not `förfallen`.

### FR-6 — Effective due date and leap-year clamp
The effective due date for month M is `YYYY-MM-DD` where DD = `min(due_day, last day of M)`.
A configured due_day of 31 therefore yields 2028-02-29 in a leap-year February and 2027-02-28 in
a non-leap one. The clamped date is stored on the record at generation time.

### FR-7 — Manual mark-paid
`POST /api/fees/{unit_id}/{month}/mark-paid` marks the (unit, month) expected record manually
paid and returns `200 {"unit_id": <int>, "month": "YYYY-MM", "status": "betald"}`. Errors:
`404` when no expected record exists (unknown unit, month not generated, month before feature
start); `409` when the record is ALREADY `betald` — whether by a manual mark or by the books
(FR-5 rule 2): an already-paid record can never be marked again; `422` on malformed month or
non-integer unit_id. The UI disables the button for betald rows, so 409 is the API guard, not the
normal path.

### FR-8 — Interaction with the existing income views: no double-counting, ever (binding rule)
Neither generation nor mark-paid ever writes to, or changes, the `transactions` table. After any
number of generate and mark-paid calls, `GET /api/transactions` totals (`sum_inflow`) for every
filter combination, and `GET /api/redovisning/{ar}`, are byte-identical to before. Monthly fee
INCOME is produced solely by the existing booking mechanisms (bulk-avgift / single transactions /
CSV import); the Uppföljning layer only READS avgift inflows to derive `betald`. The corollary
journey is a requirement too: after `POST /api/transactions/bulk-avgift` for a generated month
(e.g. 2026-01 with pris 43.00), `GET /api/fees/expected?month=2026-01` shows every item `betald`
with zero mark-paid calls, and `betald_kr` equals the booked month total.

### FR-9 — New SPA view registered in the nav
A new tab with the exact label `Uppföljning avgifter` is added to the SPA nav between `Ekonomi`
and `Kalkyl`, hash route `#/avgifter`, rendered by a new ascii-named module
`web/js/views/avgifter.js` (per the ARCHITECTURE filename rule). The seven existing tabs keep
their exact labels, hashes and order; unknown-route behavior is unchanged.

### FR-10 — View behavior: month navigation, marking, highlighting, placeholder
The view shows: heading `Uppföljning avgifter`; month navigation buttons `Förra månaden` /
`Nästa månaden` plus the month title via the existing `monthLabel()` (e.g. `januari 2026`); the
prev button carries the `disabled` attribute while the displayed month is `2026-01`. The list
renders one row per item carrying a `data-status` attribute with the exact API value
(`betald` / `förfallen` / `saknar`); `förfallen` rows additionally carry the class
`row-forfallen` and are visually highlighted (warning tone from the existing design tokens).
Row columns: beteckning, amount (`fmtKr`), due date (`fmtDate`), status chip with Swedish label
`Betald` / `Förfallen` / `Saknar`, and action button `Markera betald` — rendered `disabled` when
status is `betald`. Clicking it calls FR-7 and re-renders; on a month whose GET returned 404
(not generated) the view instead shows the placeholder text `Inga avgifter har genererats för
denna månad.` and a primary button `Generera avgifter` which calls FR-2 then re-renders. A totals
line displays `antal_enheter`, `antal_forfallna` and `forvantat_kr`/`forfallen_kr` formatted via
the existing sv-SE helpers.

### FR-11 — Persistence and reset hygiene
Expected records live in the app's existing SQLite database and survive a server restart
(same `BOSTADSRATT_DB`). `POST /api/seed/reset` also clears the expected-fee records, so after a
reset a previously generated month is again a 404 (not generated). The new records must not use
`ON DELETE CASCADE` against `units` (see edge case E5).

## Non-goals

- **No duplication of the existing bulk booking.** Studied behavior: `POST
  /api/transactions/bulk-avgift` already books monthly fee income — one avgift inflow per unit
  (`belopp = areal_m2 × pris_per_m2`, `datum = YYYY-MM-01`, `beskrivning "Avgift YYYY-MM"`, 409
  when the month is already booked). Booking the month's money is therefore an EXISTING feature;
  T04 does not replace, wrap or modify it, and adds no second income path. The delta T04 owns is
  the per-unit follow-up layer on top of it: expected records, due dates, statuses, and the
  Uppföljning view — reading avgift inflows, never writing them (FR-8).
- No late-fee interest or dröjsmålsränta calculation; no reminder letters, e-post or SMS.
- No invoice/PDF generation, no printouts.
- No partial payments, payment plans or amount disputes — a month is paid in full or unpaid.
- No bank-file import, autogiro, or payment-gateway integration.
- No rate-history or fee-schedule editor UI; the rate and due day are per-generation parameters
  with defaults (FR-2), not editable stored history.
- No changes to any existing endpoint contract, to the door-gate, or to the demo write-guard —
  the new POST routes simply inherit both postures as wired in `app/main.py`.
- No multi-association support, no per-unit fee overrides.

## Acceptance surface

All checks run like the existing suite: `pytest` with `fastapi.testclient.TestClient` on an
isolated `BOSTADSRATT_DB` file, plus content assertions on the served SPA files.

1. FR-1/FR-2: generate 2026-01 on a fresh seed → 201 `created:36`; every item's `amount` equals
   `round(areal_m2 * 43.0, 2)`; body `{"pris_per_m2": 45}` on 2026-02 → amounts use 45.
2. FR-3: regenerate 2026-03 twice + insert a unit between calls → counts 36 then 1, no duplicate
   (unit_id, month) pair exists, frozen amount survives a rate change.
3. FR-4: exact JSON shape above; items sorted by unit_id; totals arithmetic recomputed in the
   test; `as_of` respected (förfallen appears when as_of > due, vanishes when as_of ≤ due).
4. FR-5: book one single avgift tx for unit 1/2026-01 → that item betald, others unaffected;
   mark-paid unit 2 → betald; order rule 1 over 2 proven by deleting the tx after marking
   (status survives).
5. FR-6: due_day 31 → 2028-02-29 and 2027-02-28 (assert via generate + GET items for those
   months, as_of in March).
6. FR-7: 200 shape; second call 409; auto-paid (FR-5 rule 2) record also 409; unknown unit,
   un-generated month → 404; `2026-13` → 422.
7. FR-8: capture `sum_inflow` (transactions, ar=2026) and `/api/redovisning/2026` before and
   after generate + several mark-paid calls → identical; then bulk-avgift 2026-01 → all 36 items
   betald without any mark-paid, `betald_kr` = booked sum.
8. FR-9/FR-10: `GET /js/views/avgifter.js` (served static) contains verbatim `Uppföljning
   avgifter`, `Förra månaden`, `Nästa månaden`, `Markera betald`, `Generera avgifter`,
   `Inga avgifter har genererats för denna månad.`, `data-status`, `row-forfallen`;
   `GET /js/router.js` contains the registered route `avgifter` with label `Uppföljning
   avgifter`; the seven existing labels/hashes still present. Optional browser pass for the
   visual highlight.
9. FR-11: restart not needed for pytest — assert persistence via a new TestClient on the same
   DB file; seed/reset then GET → 404.

## Edge cases and error behavior

- **E1 — month before feature start (define: 404):** `2025-12` and earlier are valid in shape but
  out of scope (bokföring covers 2023–2025; follow-up is forward-looking). Both POST generate and
  GET expected answer 404 with a Swedish detail string; the SPA prev button is disabled at
  2026-01 so the user never lands there. (404 chosen over empty list so a typo'd old month can
  never masquerade as "nobody owes anything".)
- **E2 — re-generation idempotence:** covered by FR-3; a third call with a HIGHER rate changes
  no frozen amount and creates 0 records.
- **E3 — mark-paid twice:** 409 already-paid, whether the first "paid" came from a manual mark
  or from the books (FR-7). Never silent idempotence — a double booking attempt by two board
  members must surface.
- **E4 — leap-year February:** due_day clamp (FR-6) exercised with due_day=31 against 2028-02
  (29 days) and 2027-02 (28 days); status boundary with `as_of` exactly on the due date →
  `saknar`, one day later → `förfallen`.
- **E5 — unit deleted mid-month:** deletion stays possible only when nothing references the unit
  (existing 409 rule, unchanged); a unit whose only reference is its expected records CAN be
  deleted. Its existing expected records SURVIVE (frozen beteckning + amount), keep appearing in
  GET expected and totals, and can still be mark-paid — follow-up on a sold/removed unit
  continues until settled. New generate runs skip the deleted unit.
- **E6 — malformed input:** `202601`, `2026-13`, `abc`, bare `2026` as month (query or path) and
  non-integer unit_id → 422; malformed `as_of` → 422; `pris_per_m2 ≤ 0` or `due_day` outside
  1–31 → 422. Error bodies keep the app's pinned shape `{"detail": <str>}`.
- **E7 — never-generated month:** valid month ≥ 2026-01 with zero records → 404 (FR-4), which
  the SPA renders as the placeholder + Generera button (FR-10) — the ONLY way records appear.
- **E8 — reset under the new data:** `/api/seed/reset` wipes expected records too (FR-11);
  its existing 403-under-PUBLISH_MODE posture is unchanged.

## Definition of PASS_TO_PASS

Studied before writing this ticket (read-only, clone HEAD `9a9402f`): `README.md`,
`docs/ARCHITECTURE.md`, `app/domain.py`, `app/db.py`, `app/r_tx.py`, `app/r_units.py`,
`app/r_import.py`, `web/index.html`, `web/js/router.js`, `web/js/ui.js`,
`web/js/views/ekonomi.js`, and the existing test files `tests/conftest.py`,
`tests/test_api.py`, `tests/test_cache_headers.py`, `tests/test_demo_guard.py`,
`tests/test_door.py`, `tests/test_granskning.py`, `tests/test_kalkyl.py`,
`tests/test_kalkyl_seed.py`, `tests/test_publish_gate.py`.

Required green after the change, with NO modification to the listed existing test files'
assertions:

1. `python -m pytest tests/ -q` — every existing test file above passes (new tests for T04 may
   be ADDED as new files only).
2. Every existing route keeps its documented contract from the `docs/ARCHITECTURE.md` API table:
   `/api/units` CRUD, `/api/members`, `/api/rights`, `/api/transactions` CRUD + filters +
   `/bulk-avgift`, `/api/kalkyl`, `/api/granskning`, `/api/redovisning/*`, `/api/bokslut`,
   `/api/import/transactions.csv`, `/api/assumptions` (GET+PUT), `/api/seed/reset`.
3. Door-gate (token-set and open postures) and demo write-guard behavior unchanged; the new
   `/api/fees/*` mutations respect both like every other route.
4. The seven existing SPA tabs keep exact labels, hashes and order; `years.js`, `ui.js` helpers
   and the `Ekonomi` view keep working unmodified (reuse, do not fork them).
5. `docs/ARCHITECTURE.md` is EXTENDED (new router row + new API rows) — an extension is required
   doc hygiene; a rewrite of existing pinned rows is not.

## Data and seed hooks

- Seed dataset is UNCHANGED (36 units, 10 members, transactions 2023-01→2025-12, bokslut 2023 +
  2024, assumptions row, demo suffixes). The expected-fee table starts EMPTY on a fresh seed —
  the first visit to any month therefore shows the placeholder + Generera flow by design.
- Defaults live in the new module: feature start `2026-01`, rate default `43.00` (the latest
  seeded 2025 level), due day `26`.
- Test isolation hooks are the existing ones: `BOSTADSRATT_DB` env to a scratch file per test
  module, `conftest.py` collection posture for the door/guard import condition, `/api/seed/reset`
  (extended to wipe the new table). `as_of` (FR-4) is the built-in determinism hook for
  status/date derivation — no clock patching needed in tests.
- No new seed rows, no new seed parameters.

## Absence-proof

`git grep -il <term>` over the clone (all tracked files) returned ZERO files for each of the six
feature terms, so nothing in the existing repo pre-empts this feature's names or UI copy.
Commands run 2026-12-16 from the directory containing `sandbox/bostadsratt-a` (clone HEAD
`9a9402f`, clean tree); each printed NO output and exit 1 (= no match):

```
$ git -C sandbox/bostadsratt-a grep -il "förväntad"

$ git -C sandbox/bostadsratt-a grep -il "förväntade avgifter"

$ git -C sandbox/bostadsratt-a grep -il "förfallen"

$ git -C sandbox/bostadsratt-a grep -il "dröjsmål"

$ git -C sandbox/bostadsratt-a grep -il "mark-paid"

$ git -C sandbox/bostadsratt-a grep -il "fee-schedule"

```

(Orchestrator pre-verified the same zero-hits the same day; the outputs above are the ticket's
own re-verification.)

## Amendments (pre-freeze)

Pre-freeze contract pins for the sealed suite (`tests-sealed/T04/`), adjudicated
from the read-only clone at HEAD `9a9402f` per the MC 13495 screening
(`tests-sealed/T04/SCREEN-findings.md`, fix pass 2026-12-17). These pin
EXISTING contracts only — no T04 behaviour is added, relaxed or moved; the
builder may not change anything in these rows (Non-goals: "No changes to any
existing endpoint contract"). Each row names its clone source.

- **A-1 — bulk-avgift request shape** (false-red fix, screen P1): `POST
  /api/transactions/bulk-avgift` takes JSON body `{"manad": "YYYY-MM",
  "pris_per_m2": <number>}` — `manad` must match `^\d{4}-(0[1-9]|1[0-2])$` and
  `pris_per_m2` must be > 0 (else 422); success is `201 {"created": <n>}`; an
  already-booked month stays 409. Source: `app/r_tx.py` (`BulkIn`,
  `bulk_avgift`). The suite sends exactly this body.
- **A-2 — POST /api/transactions required-field set**: `datum` (valid ISO
  date), `belopp` (> 0), `riktning` in {`inflow`,`outflow`} and `kategori`
  (the app's 11 categories, incl. `avgift`) are REQUIRED; `beskrivning`,
  `unit_id`, `referens` optional; success `201` with the created row. Source:
  `app/r_tx.py` (`TxIn`, `create_tx`).
- **A-3 — GET /api/transactions response**: `{"items": [...], "sum_inflow":
  <num>, "sum_outflow": <num>}`; `items` are `SELECT *` rows with columns
  `id, datum, belopp, riktning, kategori, beskrivning, unit_id, referens`
  (id key `id`); filters `ar`, `manad`, `enhet`, `rikting`, `kategori`; the
  list is UNPAGINATED. Sources: `app/r_tx.py` (`list_tx`), `app/db.py`
  (`CREATE TABLE transactions`).
- **A-4 — unit registration/deletion** (used by the FR-3 completion leg and the
  E5 leg): `POST /api/units` requires the full row `{"beteckning", "area_tal",
  "areal_m2", "rum", "vaning", "upplatelsetyp"}` and returns `201` with the
  created row (duplicate beteckning 409); `DELETE /api/units/{id}` returns
  `204`, or `409` while rights/transactions reference the unit — expected-fee
  records must NEVER enter that 409 check and must not cascade (E5/FR-11).
  Source: `app/r_units.py`.
- **A-5 — launch and isolation posture** (false-red fix, screen P2): the
  server entry is `python app/server.py` run from the repo root, binding the
  `PORT` env (clone default 8651) on loopback under the harness; DB file via
  `BOSTADSRATT_DB`; the harness runs the server with `SYRSAN_DOOR_TOKEN` set
  (door ARMED) and every client request carries cookie `syrsan_door`. This is
  the app's own `tests/conftest.py` "collection posture": arming the door is
  what skips the `DemoWriteGuard` 10-writes/300 s token bucket that would
  otherwise false-red the suite's per-test `POST /api/seed/reset`. With
  `PUBLISH_MODE` unset, `POST /api/seed/reset` answers `200`. Sources:
  `app/server.py`, `app/main.py`, `app/door.py`, `app/demo_guard.py`,
  `app/r_import.py`.
- **A-6 — seed-size enforcement**: §Data's "36 units" is asserted literally by
  the `seed_units` fixture (was: only "non-empty").
- **A-7 — SPA pins restored (acceptance #8, screen P2)**: the crawler's own
  fetched-module set must contain a module URL ending `/js/views/avgifter.js`
  (FR-9 filename pin, served from `web/js/views/avgifter.js`); the route key
  `avgifter`, the FR-10 hooks `data-status`/`row-forfallen` and the seven
  existing route hashes are matched only in QUOTED contexts (comment-
  incidental strings excluded; a comment that itself quotes an identifier is
  the accepted residual); all seven existing tab labels (`Översikt`,
  `Lägenheter`, `Medlemmar`, `Ekonomi`, `Kalkyl`, `Granskning`,
  `Årsredovisning`) are pinned. Nav ORDER remains the spec's optional browser
  pass — recorded limit. Source: `web/js/router.js`, `web/index.html`.
- **A-8 — totals are exact sums, never re-rounded** (clarifications
  "Rounding"): the FR-4 totals recompute asserts strict float equality on the
  API's own returned numbers; if a recorded reference run shows order-
  dependent float noise, relax to `abs_tol=1e-6` AT FREEZE and note it on the
  seal — the former `abs_tol=0.01` is retired.
- **A-9 — recorded snapshot deviation**: the FR-8 byte-snapshot uses
  `/api/redovisning/2024` + `/api/redovisning/2023` (seeded bokslut years) plus
  `ar=2026`, `ar=2025` and `kategori=avgift` transaction filters, deliberately
  instead of acceptance #7's example `redovisning/2026` (no seeded bokslut for
  2026 — the literal example would false-red); recorded so the seal is not read
  as covering the literal example.

Restart persistence (acceptance #9, screen contract-gap row) is now sealed by a
SECOND server process spawned on a free loopback port against the SAME
`WFAB_DB` file (`tests-sealed/T04/conftest.py` fixture `spawn_server`, test in
`test_fr11_reset.py`) — the HTTP-surface equivalent of the spec's "new
TestClient on the same DB file". The whole-text byte comparison (FR-8) is kept
per the spec's own "byte-identical" wording; determinism against the reference
run is a seal-time check. MC 13495.
