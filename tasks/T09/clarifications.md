# T09 — Clarifications (product-level answers)

## Q1 — Why can't an `avholden` meeting be deleted, and what do I do about a wrong mark?

A meeting marked `avholden` carries the association's minutes — its punkter and their
`beslut` markers are the board's decisions on the record. Deleting the event row would
silently erase the evidence that the meeting happened and orphan its decisions, so the API
answers `409 "avhållet möte kan inte raderas"`. A wrong mark is a data-entry error, not a
historical fact: the honest correction path is the pinned escape hatch — `PUT
/api/motes/{id}` with `status:"planerad"` (status may move both ways), then `DELETE` →
204, which removes the meeting and its punkter together. This also keeps the existing
reference-guard delete idiom (`409` while something meaningful references the row) intact
instead of inventing a second deletion philosophy.

## Q2 — Why does a decision (`beslut`) on a point of a PLANNAD meeting answer 409?

Because the register would otherwise record that a meeting decided something the register
itself still claims has not happened — a contradiction on the board's own document. The
order of operations is pinned: mark the meeting `avholden` (the meeting happened), THEN
mark each point `godkänd`/`förkastad`. 409 with the Swedish reason ("beslut kan bara fattas
i ett avhållet möte") teaches that order at the moment it matters, instead of accepting the
data and letting the list views disagree with the decisions they show. Note the deliberate
asymmetry: creating punkter is allowed under EITHER status (minutes are typed up AFTER the
meeting), only the decision marker is gated.

## Q3 — Must `ansvarig` exist? What exactly is matched, and why a name and not a member id?

Yes — at write time. The submitted string, trimmed and case-folded, must equal the
case-folded `fornamn + " " + efternamn` of EXACTLY one existing member: no match → 422
`"ansvarig måste vara en befintlig medlem"`, several → 422 `"ansvarig är tvetydig — flera
medlemmar har samma namn"` (the seed has no duplicates, but the existing member POST
accepts duplicates, so the rule is pinned, not undefined). What gets STORED is a name
SNAPSHOT: the member's canonical full name as text, not a foreign key. Minutes are
historical documents — a point decided in February keeps saying who was responsible even
after that person leaves and is deleted through the existing member CRUD. The snapshot is
also what keeps the EXISTING `DELETE /api/members/{id}` contract byte-identical (its only
409 reference check is `rights`, §Context C-5 of the spec): a text snapshot adds no
reference to guard, so no existing behavior widens.

## Q4 — Which date-validity rules apply, and where does the app validate dates TODAY?

Exactly the app's own rule, reused verbatim in semantics: the strict ISO check
`is_valid_iso_date` in `app/r_tx.py` — shape `^\d{4}-\d{2}-\d{2}$` AND a real calendar date
via `date.fromisoformat`, so `2026-02-30`, `2025-02-29` (2025 is not a leap year),
`2026-2-10` and `20260210` are ALL invalid. (The dispatch asked to check `domain.py`:
`domain.py` contains NO date validation — it is pure math/string-comparison and only
compares already-ISO strings; the validator that `r_tx.py`/`r_import.py` share is the one
quoted in spec §C-3.) T09's `datum`, `forfallen` and `as_of` all reuse it, each with its
own byte-pinned Swedish message following the app's phrasing pattern. Dates stay plain ISO
strings with no clock/timezone conversion anywhere, the app-wide convention.

## Q5 — FK rules, in plain words (the schema excerpt in the spec is not optional reading)?

The app sets `PRAGMA foreign_keys=ON` on every connection (`app/db.py`), so foreign keys
are LIVE, not decorative. Consequences pinned: inserting a punkt for a nonexistent meeting
would be REJECTED by sqlite itself — which must never surface, so the endpoint 404s
first (the existing `_check_unit` idiom). Deleting a meeting that still has punkter fails
at sqlite level UNLESS the FK is declared `ON DELETE CASCADE` or the router deletes the
punkter first; either implementation is fine, but the observable contract is fixed: after a
`planerad` meeting's 204, no punkt of it appears anywhere (E9). `punkter.ansvarig`
deliberately has NO foreign key (Q3): snapshots must survive member deletion.

## Q6 — Why is an empty register / empty överblivna a 200, never a 404?

An empty mötes register is the normal state of a board that has not used the feature yet
(the seed ships it empty), and an empty överblivna on a given date is the GOOD news the
endpoint exists to report ("nothing left over"). A 404 would make "all is settled"
indistinguishable from "you mistyped the date" — a typo is exactly the accident this view
must not hide. Malformed input is therefore the loud failure instead: bad `as_of`/`datum`/
`forfallen` shape or calendar, empty `amne`/`rubrik`, out-of-enum `status`/`beslut` all
422 with the pinned Swedish message; only nonexistent ROWS (404 "mötet finns inte" /
"punkten finns inte") are 404.

## Q7 — `as_of`: default, strictness, and why förfallen is not a filter?

Omitted `as_of` defaults to the server's current date (`date.today()`, plain ISO — no
timezone math anywhere, the app's convention); deterministic tests pass `as_of` explicitly,
which is why the parameter exists. The cut is STRICT: punkter of meetings dated exactly
`as_of` are that meeting's agenda, not leftovers — "överblivna FÖRE mötet" (Q: is the
boundary inclusive? A: no, spec E1/worked example 11). The selection is the DECISION
register: `beslut IS NULL` from meetings before the date, meetings of either status (a
meeting that should have happened but was never marked `avholden` is precisely a leftover
risk). `forfallen` is NOT filtered — the point of the view is "what lacks a decision", and
`forfallen` is priority data riding on each returned row for the board to sort its agenda
by; filtering by it would hide open-but-not-yet-due points, which is exactly how items
fall between meetings.

## Q8 — One-way decision: how do I fix a decision marked wrong?

Delete the punkt (`DELETE ... /punkter/{id}` → 204, allowed whatever the meeting status and
even when decided) and re-add it with the corrected rubrik/ansvarig/förfallen; the new row
starts with `beslut: null` and is decided once, correctly. `PUT` deliberately CANNOT touch
`beslut` — a body carrying a `beslut` key leaves it untouched — and re-`beslut`ing answers
409, never silent idempotence, so two board members can't disagree by overwriting each
other in place. This spec is a simple ledger, not a workflow engine: no decision history,
no audit trail (Non-goals).

## Q9 — Can status flip back `avholden` → `planerad`, and what happens to decisions then?

Yes — the flip is the pinned escape hatch (Q1) and `PUT` is a plain full-row update.
Already-recorded `beslut` markers SURVIVE the flip (they live on the punkter, and only
FR-8's gate looks at the meeting's status). Rationale: a wrong mark is a clerical error;
decisions the board actually took must not evaporate because someone clicked the status
wrong. If the meeting truly never happened, deleting it (flip → 204) takes its punkter —
and their markers — with it, consistently (E3/E9).

## Q10 — Two 422 shapes already exist in the app; which one does T09 promise?

Both exist today and the spec pins which is which: business validations raised as
`HTTPException(422, "<svenska>")` produce `{"detail": "<str>"}` (the `manad_like` idiom),
while pydantic-level failures (pattern/type) produce FastAPI's automatic `{"detail": [...]}`
list (the `BulkIn`/`TxIn` idiom) — the front-end `api.js` already maps both to human
Swedish. Every validation NAMED in the spec's endpoint table is pinned to the manual
string shape (byte-exact message); wrong JSON types and non-integer path ids are pinned by
STATUS only (422). This keeps the suite's byte-exact assertions on real contract strings
without pretending the automatic shape doesn't exist.

## Q11 — Ordering keys and empty-state strings, pinned once?

Meetings: `(datum, id)` ascending — same direction as the existing `ORDER BY datum, id`
transaction list. Punkter within a meeting: `id` ascending (insertion = protocol order).
Överblivna: `(mote_datum, punkt id)` ascending. All total, no ties, no clock dependence.
Empty states are HTTP 200 with empty collections (Q6); the SPA's pinned copy: empty-state
title `Inga möten har bokats`, sections/buttons `Boka möte`, `Ny punkt`,
`Markera som avhållet`, `Godkänn`, `Förkasta`, section `Överblivna punkter`, chips
`Planerad`/`Avholden`/`Godkänd`/`Förkastad` — reused `.empty-state`/`.badge` classes,
never forked helpers.

## Q12 — Dev reset and restart posture for the new tables?

`motes`/`punkter` persist across server restarts in the same `BOSTADSRATT_DB` file (the
persistence leg uses a new client on the same file, the HTTP-surface equivalent of a
restart). The existing dev-only `POST /api/seed/reset` is the suite's reset hook and now
ALSO wipes the two new tables (children first, the FK of Q5 bites); its `{"ok": true}`
response, seed-recreation and the `403` under `PUBLISH_MODE=1` are unchanged. The sealed
posture is the existing `conftest.py` one: door token set at collection (skips the demo
write-guard bucket), popped before tests, `PUBLISH_MODE` unset — the harness's HTTP legs
run the real server (`python app/server.py`, `PORT` env) with `SYRSAN_DOOR_TOKEN` set and
the `syrsan_door` cookie, exactly as T03/T04 state.
