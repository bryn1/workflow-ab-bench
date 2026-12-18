# Task T05 — Depotr (parking-garage register with tiered fees and monthly statements)

Greenfield task. The implementer builds this service from scratch: stdlib-only Python
HTTP (no third-party packages) with SQLite for persistence. The service reads the
`PORT` environment variable (default 8000). All behaviour below is deterministic and
machine-assertable — no wall-clock reads, no randomness, no human judgment.

## User story

We are a small parking-garage operator calling ourselves "Depotr". Today arrivals and
departures live on paper and the end of the month is guesswork: staff reconstruct how
long each car sat, and every fee dispute ends in a shrug because nobody trusts the
scribbled totals.

As the operator I want to keep a list of garages with capacities, register license
plates to a garage with a holder name, record entry and exit events, have the fee for
every completed stay computed from a fixed, self-contained fee tier table, have entries
refused while a garage is full, and get a monthly statement per plate derived purely
from the stored events. Every total must be plain deterministic arithmetic — the
service never looks at a wall clock; the caller always supplies the instants,
including the "as of" instant of a report. The service speaks Swedish to the operator
(user-facing copy: "Depotr"); the API contract below is what gets built.

## Functional requirements

FR-1: Running `python3 app.py` from the sandbox root starts the service listening on the TCP port named in env var `PORT` (default 8000 when `PORT` is unset), reachable at `http://127.0.0.1:<port>`, answering an HTTP request within 5 seconds of launch. Implementation uses only the Python 3 standard library (for example `http.server` and `sqlite3`) — no third-party packages, no install step.
FR-2: Persistence is a SQLite file whose path comes from env var `DEPOTR_DB` (default `depotr.db` resolved against the working directory); a fresh (non-existent) file yields a factory-empty service, and deleting that file while the service is stopped yields a factory-empty service on next start.
FR-3: Every non-empty response has `Content-Type: application/json`; every successful DELETE is 204 with no body; every 4xx response carries a JSON object with exactly one key `"error"` whose value is a non-empty string (byte-exact text is pinned only where this spec quotes one, see FR-16); any path matching no defined route answers 404 with such a body.
FR-4: GET /api/garages returns 200 with a JSON array of every garage as {"id","name","capacity"} in ascending id order, and [] before any garage exists.
FR-5: POST /api/garages with {"name": <non-empty string>, "capacity": <integer >= 1>} creates a garage and returns 201 with {"id","name","capacity"}; ids are positive integers 1,2,3,... in creation order.
FR-6: POST /api/garages returns 400 and creates nothing when `name` is missing, empty, whitespace-only or not a string, or when `capacity` is missing, not an integer (JSON `true`/`false` do not count as integers) or below 1.
FR-7: POST /api/garages returns 409 and creates nothing when the name equals an existing garage's name (case-insensitive after trimming surrounding whitespace); the stored name is the one given, first spelling wins.
FR-8: GET /api/garages/<id> returns 200 with {"id","name","capacity","registered_count","parked_count"} where registered_count is the number of registrations in that garage and parked_count is the number of those registrations that currently have an open session; 404 for an unknown id.
FR-9: DELETE /api/garages/<id> returns 204 and removes the garage when it has no registrations, returns 409 and changes nothing while it still has registrations, and returns 404 for an unknown id.
FR-10: A plate identifier — in a request body, a path segment or a query parameter — is trimmed of surrounding whitespace and uppercased ASCII-normalized, and must then match `^[A-Z0-9]{2,10}$`; a malformed plate is a 400 everywhere it is supplied; stored and returned plates are the normalized uppercase form. A holder value is a string trimmed of surrounding whitespace, stored trimmed, and must be non-empty after trimming, else 400.
FR-11: POST /api/garages/<id>/registrations with {"plate","holder"} registers the plate with that garage and returns 201 with {"plate","garage_id","holder"}; 404 for an unknown garage; 409 when the plate is already registered anywhere in the system — plates are unique system-wide, one garage per plate.
FR-12: GET /api/garages/<id>/registrations returns 200 with a JSON array [{"plate","holder"}] in ascending plate order (ASCII byte order), [] when the garage has none; 404 for an unknown garage.
FR-13: Every datetime parameter (`ts`, `as_of`) must match exactly `^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$` and name a real Gregorian calendar moment (2026-02-29 does not, 2028-02-29 does); no timezone suffix, no UTC offset, no fractional seconds — anything else is a 400.
FR-14: POST /api/plates/<plate>/entry with {"ts": <datetime>} opens a session for the registered plate in its garage and returns 201 with {"plate","garage_id","kind":"entry","ts"}; the garage comes from the plate's registration.
FR-15: Entry returns 404 for an unregistered plate and 409 when the plate already has an open session, or when `ts` is not strictly later than that plate's most recently recorded event `ts` (a plate's very first recorded event accepts any FR-13-valid `ts`).
FR-16: Capacity is enforced on entry against the recorded ledger state: if the garage's parked_count already equals its capacity, the entry request returns 409 and nothing is recorded — parked_count, events and statements are unchanged. Capacity counts parked cars (open sessions), not registrations. The capacity refusal body is pinned byte-for-byte: parsed JSON with the single key `"error"` and value exactly `"Garaget är fullt"` (`ä` is U+00E4, UTF-8 bytes 0xC3 0xA4).
FR-17: DELETE /api/plates/<plate> returns 404 for an unregistered plate and 409 without change while that plate's session is open; on 204 it removes the registration AND every recorded event of the plate — afterwards the plate's events endpoint, statements, and any entry/exit call for it return 404, while the plate may later be registered again like a new car.
FR-18: POST /api/plates/<plate>/exit with {"ts": <datetime>} closes the plate's open session and returns 201 with {"plate","garage_id","kind":"exit","ts","minutes","fee_sek"} where minutes = floor((exit_ts − open entry_ts) in seconds / 60) and fee_sek comes from the FR-19 table.
FR-19: The fee table is self-contained and pinned (integer SEK): minutes <= 30 → 0; 31–120 → 15; 121–240 → 30; 241–480 → 60; minutes >= 481 → 95. Pinned boundaries: 30→0, 31→15, 120→15, 121→30, 240→30, 241→60, 480→60, 481→95.
FR-20: Exit returns 404 for an unregistered plate and 409 when the plate has no open session or its `ts` is at or before the open session's entry `ts`.
FR-21: GET /api/plates/<plate>/events returns 200 with a JSON array [{"id","kind","ts"}] of the plate's recorded events in ascending id — ids are system-wide positive integers 1,2,3,... in recording order, kind is exactly "entry" or "exit" — [] for a registered plate with no events, 404 for an unregistered plate.
FR-22: GET /api/statement?plate=<plate>&month=<YYYY-MM>&as_of=<datetime> returns 200 with {"plate","month","as_of","sessions","total_minutes","total_fee_sek","open"} where `sessions` is the array of billed sessions {"entry_ts","exit_ts","minutes","fee_sek"} in ascending entry_ts order, and `plate` (normalized), `month` and `as_of` echo the request.
FR-23: Billing rule — a session is billed to the calendar month containing its exit `ts` (its entry may lie in an earlier month), and only sessions whose exit `ts` is at or before `as_of` are billed.
FR-24: Visibility rule against `as_of` — events with `ts` after `as_of` are invisible to the statement; `open` is {"entry_ts": <entry ts>} when the plate has an entry at or before `as_of` whose exit (if recorded at all) is after `as_of`, otherwise `open` is null. An open session contributes nothing to totals.
FR-25: Totals rule — `total_minutes` is the sum of the billed sessions' minutes and `total_fee_sek` the sum of their fee_sek, both integers; a month with nothing billed returns 200 with sessions [], both totals 0 and open null — an empty statement is not an error.
FR-26: Statement errors — 400 for a missing, non-string or malformed `plate`, for a `month` not matching `^\d{4}-(0[1-9]|1[0-2])$` (any 4-digit year is accepted), or for a missing or FR-13-invalid `as_of`; 404 when a valid normalized plate has no registration. Extra query parameters are ignored.
FR-27: The service never reads the wall clock and uses no randomness: any sequence of API calls replayed against an identically seeded database produces byte-identical responses.
FR-28: State survives a restart: after stopping the service and starting it again against the same `DEPOTR_DB`, garages, registrations, events and every statement read back unchanged.

## Non-goals

- No web UI, no HTML pages — JSON API only.
- No authentication, API keys or per-operator accounts; one trusted operator.
- No editing of anything: garages, registrations and events are immutable once created
  (events have no update or single-delete endpoint); the only corrections are the two
  deletes — DELETE /api/garages/<id> (FR-9) and DELETE /api/plates/<plate> (FR-17,
  clarified in Q8).
- No reservations, pre-booking, barrier or payment hardware, no invoices or receipts —
  a statement is computed data, not a billing document.
- No time zones, no daylight saving, no wall clock: every instant is a caller-supplied
  naive value (FR-13).
- No concurrent-write guarantees; the acceptance checks are strictly sequential.

## Acceptance surface

Service start (sandbox root): `DEPOTR_DB=<path> PORT=<port> python3 app.py` —
stdlib-only, no install step. Base URL `http://127.0.0.1:<port>`.

| Verb | Path | Request | Success | Failure |
|---|---|---|---|---|
| GET | /api/garages | — | 200 [{"id","name","capacity"}] | — |
| POST | /api/garages | {"name","capacity"} | 201 {"id","name","capacity"} | 400, 409 |
| GET | /api/garages/<id> | — | 200 {"id","name","capacity","registered_count","parked_count"} | 404 |
| DELETE | /api/garages/<id> | — | 204 | 404, 409 |
| POST | /api/garages/<id>/registrations | {"plate","holder"} | 201 {"plate","garage_id","holder"} | 400, 404, 409 |
| GET | /api/garages/<id>/registrations | — | 200 [{"plate","holder"}] | 404 |
| DELETE | /api/plates/<plate> | — | 204 | 404, 409 |
| POST | /api/plates/<plate>/entry | {"ts"} | 201 {"plate","garage_id","kind","ts"} | 400, 404, 409 |
| POST | /api/plates/<plate>/exit | {"ts"} | 201 {"plate","garage_id","kind","ts","minutes","fee_sek"} | 400, 404, 409 |
| GET | /api/plates/<plate>/events | — | 200 [{"id","kind","ts"}] | 404 |
| GET | /api/statement?plate=&month=&as_of= | — | 200 {"plate","month","as_of","sessions","total_minutes","total_fee_sek","open"} | 400, 404 |

Pinned object shapes: garage {"id": int, "name": str, "capacity": int}; registration
{"plate": str, "holder": str}; event {"id": int, "kind": "entry"|"exit", "ts": str};
billed session {"entry_ts": str, "exit_ts": str, "minutes": int, "fee_sek": int};
statement {"plate": str, "month": str, "as_of": str, "sessions": [session],
"total_minutes": int, "total_fee_sek": int, "open": null | {"entry_ts": str}}.
Plates are normalized per FR-10; datetimes are naive FR-13 strings — no timezone, no
DST; months match `^\d{4}-(0[1-9]|1[0-2])$`. Every 4xx body is a JSON object with the
single key `"error"` (FR-3); only the capacity refusal's copy is byte-pinned (FR-16).
The full behaviour set FR-1..FR-28 is entirely new: every acceptance check
(P-1..P-n in the acceptance suite keyed to these FRs) is a new-behaviour check.

## Edge cases and error behavior

EB-1: Full garage: with parked_count already at capacity an entry returns 409 with the FR-16 byte-pinned body, and GET /api/garages/<id> plus the plate's events are unchanged (FR-16).
EB-2: Repeated events: a second entry while a session is open returns 409 (FR-15); an exit when no session is open returns 409 (FR-20); nothing is recorded and there is no deduplication key — exactly one 201 exists per recorded event (see Q2 in clarifications).
EB-3: Malformed datetimes — "2026-03-02 08:15", "2026-03-02T08:15", "2026-03-02T08:15:00Z", "2026-02-29T00:00:00" — each return 400 from entry, exit and the statement; a valid-shaped event whose `ts` is not strictly later than that plate's last event returns 409 (a state refusal, not a format refusal).
EB-4: Plate shapes — lowercase "abc123" is accepted and stored as "ABC123"; "ABC 123", "ABC-123", "A", "ÖPN123" (Swedish `ö` is not in the plate alphabet), an empty string and a non-string each return 400 and register or resolve nothing.
EB-5: Sub-minute stay: an exit 30 seconds after the open entry returns minutes 0 and fee_sek 0 (floor rule); an exit at the exact second of the entry returns 409 (FR-20).
EB-6: Fee boundaries: 30, 31, 120, 121, 240, 241, 480 and 481 minutes each price per the FR-19 pinned boundary list.
EB-7: Month boundary: an exit at 2026-03-31T23:59:59 bills to 2026-03; an exit at 2026-04-01T00:00:00 bills to 2026-04; an `as_of` exactly equal to a session's exit `ts` includes it (at-or-before rule, FR-23).
EB-8: Statement emptiness and errors: month "2026-13" or "2026-3" returns 400; a missing `as_of` returns 400 (no default exists — the service has no clock); a registered plate with nothing billed returns the FR-25 zeroed 200; an unregistered plate returns 404.
EB-9: Delete semantics: DELETE of a garage that has registrations returns 409 and the garage remains with unchanged counts; DELETE of a plate whose session is open returns 409 and parked_count is unchanged; after the session is closed, DELETE /api/plates/<plate> returns 204, the plate's events, statement and any later entry/exit call return 404, and the same plate may later be registered again (FR-9, FR-17; the full ruling is Q8 in clarifications).
EB-10: An unknown route (e.g. GET /api/nothing) returns 404 with the FR-3 error body; DELETE of an unknown garage id or unknown plate returns 404.

## Definition of PASS_TO_PASS

| Set | Status | Basis |
|---|---|---|
| PASS_TO_PASS | N/A — greenfield row | This task builds a brand-new service in an empty repository; no prior implementation and no pre-existing test suite exist, so there is no earlier passing behaviour that could regress. Every check keyed to FR-1..FR-28 is a PASS_TO_NEW check; any regression rule for later tasks is defined against the state this task's suite freezes. |

## Data and seed hooks

Bootstrap (factory-empty service on a scratch port):

```bash
cd <sandbox root>                       # the directory containing app.py
rm -f /tmp/t05-depotr.db
DEPOTR_DB=/tmp/t05-depotr.db PORT=8156 python3 app.py &
sleep 1
curl -s http://127.0.0.1:8156/api/garages   # expect: []
```

Seed (exact order):

```bash
BASE=http://127.0.0.1:8156
curl -s -X POST $BASE/api/garages -H 'content-type: application/json' -d '{"name":"Sentrum","capacity":2}'
curl -s -X POST $BASE/api/garages -H 'content-type: application/json' -d '{"name":"Väst","capacity":1}'
curl -s -X POST $BASE/api/garages/1/registrations -H 'content-type: application/json' -d '{"plate":"ABC123","holder":"Anna Andersson"}'
curl -s -X POST $BASE/api/garages/1/registrations -H 'content-type: application/json' -d '{"plate":"xyz789","holder":"Bo Bengtsson"}'
curl -s -X POST $BASE/api/garages/1/registrations -H 'content-type: application/json' -d '{"plate":"DEF456","holder":"Eva Eriksson"}'
```

Resulting state: garages 1=Sentrum (capacity 2), 2=Väst (capacity 1); registrations on
garage 1 with stored plates ABC123, XYZ789 (input lowercase, stored uppercase per
FR-10) and DEF456. Registering ABC123 in garage 2 as well returns 409 (plates are
system-unique, FR-11). Mid-check: GET /api/garages/1 now shows
registered_count 3, parked_count 0.

Worked example (the deterministic arithmetic every fee and statement claim is checked
against). Timeline, recorded in this exact order; each line is one POST to
`/api/plates/<plate>/entry` or `/api/plates/<plate>/exit` with the shown `ts`:

| # | plate | call | ts | expected result |
|---|---|---|---|---|
| 1 | ABC123 | entry | 2026-03-02T08:15:00 | 201; garage 1 parked_count 1 |
| 2 | XYZ789 | entry | 2026-03-02T09:00:00 | 201; parked_count 2 (garage now full) |
| 3 | DEF456 | entry | 2026-03-02T09:10:00 | 409 {"error":"Garaget är fullt"}; nothing recorded (FR-16) |
| 4 | XYZ789 | exit | 2026-03-02T09:20:00 | 201 minutes 20, fee_sek 0 |
| 5 | DEF456 | entry | 2026-03-02T09:30:00 | 201 (parked_count back to 2: ABC123+DEF456) |
| 6 | DEF456 | exit | 2026-03-02T09:45:00 | 201 minutes 15, fee_sek 0 |
| 7 | ABC123 | exit | 2026-03-02T10:45:00 | 201 minutes 150, fee_sek 30 |
| 8 | ABC123 | entry | 2026-03-05T18:00:00 | 201 |
| 9 | ABC123 | exit | 2026-03-06T08:00:00 | 201 minutes 840, fee_sek 95 |
| 10 | XYZ789 | entry | 2026-03-10T10:00:00 | 201 |
| 11 | XYZ789 | exit | 2026-03-10T10:30:00 | 201 minutes 30, fee_sek 0 (exactly 30 is free) |
| 12 | ABC123 | entry | 2026-03-10T14:00:00 | 201 |
| 13 | ABC123 | exit | 2026-03-10T16:01:00 | 201 minutes 121, fee_sek 30 (lower tier boundary) |
| 14 | DEF456 | entry | 2026-03-31T20:00:00 | 201 |
| 15 | DEF456 | exit | 2026-04-02T09:00:00 | 201 minutes 2220, fee_sek 95 (billed to April) |

Minutes derivation, line by line (exit − open entry, floor to whole minutes):

- Step 4: 09:20 − 09:00 = 20 min → <= 30 → 0 SEK.
- Step 6: 09:45 − 09:30 = 15 min → <= 30 → 0 SEK.
- Step 7: 10:45 − 08:15 = 2 h 30 min = 120 + 30 = 150 min → 121–240 → 30 SEK.
- Step 9: 2026-03-05T18:00 → 2026-03-06T08:00 = (24 − 18) + 8 = 14 h = 14 × 60 = 840 min → >= 481 → 95 SEK.
- Step 11: 10:30 − 10:00 = 30 min exactly → <= 30 → 0 SEK.
- Step 13: 16:01 − 14:00 = 2 h 1 min = 120 + 1 = 121 min → 121–240 → 30 SEK.
- Step 15: 2026-03-31T20:00 → 2026-04-01T20:00 = 24 h; 2026-04-01T20:00 → 2026-04-02T09:00 = 13 h; 24 + 13 = 37 h = 37 × 60 = 2220 min → >= 481 → 95 SEK.

Statements after the full timeline (GET /api/statement):

| plate | month | as_of | billed sessions (entry→exit, min, SEK) | total_minutes | total_fee_sek | open |
|---|---|---|---|---|---|---|
| ABC123 | 2026-03 | 2026-04-01T00:00:00 | (03-02T08:15→10:45, 150, 30), (03-05T18:00→03-06T08:00, 840, 95), (03-10T14:00→16:01, 121, 30) | 150 + 840 + 121 = 1111 | 30 + 95 + 30 = 155 | null |
| ABC123 | 2026-03 | 2026-03-04T12:00:00 | only (03-02T08:15→10:45, 150, 30) — the 03-05 session is invisible (FR-24) | 150 | 30 | null |
| XYZ789 | 2026-03 | 2026-04-01T00:00:00 | (03-02T09:00→09:20, 20, 0), (03-10T10:00→10:30, 30, 0) | 20 + 30 = 50 | 0 + 0 = 0 | null |
| DEF456 | 2026-03 | 2026-04-01T00:00:00 | only (03-02T09:30→09:45, 15, 0) | 15 | 0 | {"entry_ts":"2026-03-31T20:00:00"} |
| DEF456 | 2026-04 | 2026-04-03T00:00:00 | (2026-03-31T20:00→2026-04-02T09:00, 2220, 95) — entered in March, billed in April (FR-23) | 2220 | 95 | null |

Final mid-check after the timeline: GET /api/garages/1 →
{"id":1,"name":"Sentrum","capacity":2,"registered_count":3,"parked_count":0}.

Reset: stop the service, `rm -f /tmp/t05-depotr.db`, start again → factory-empty (FR-2).
