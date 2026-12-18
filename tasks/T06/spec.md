# T06 — Öppettider: store opening-hours service (template + exception calendar, clock-free query API)

Greenfield task. The implementer builds this service from scratch: stdlib-only Python
HTTP (no third-party packages) with SQLite for persistence. The service reads the
`PORT` and `ÖPPETRIDR_DB` environment variables. All behaviour below is deterministic
and machine-assertable — the service never reads the wall clock, uses no randomness,
and every time-dependent query takes its instant explicitly (`as_of`, `vecka`). The
service speaks Swedish to its users (product voice "Öppettider"); the error strings
quoted in this document are byte-exact contracts.

## User story

I run the corner shop "Kolonialen" and two sister stores. My opening hours follow a
weekly rhythm — longer on Mondays, short on Saturdays, shut on Sundays — but the
calendar keeps interrupting: personnel training day closes the store on a Tuesday,
the nyår quotation keeps us open Friday evening past closing, and one Advent Sunday
we open voluntarily. Today customers phone to ask "är det öppet?" and I answer from
memory.

I want a service where I keep the weekly template per store (open/close intervals
per weekday, several intervals per day allowed — lunch breaks included), a calendar
of exception dates per store (stängd-dagar that close an otherwise-open day, extra
öppna-dagar that open an otherwise-closed one, optionally with their own hours), and
two honest read APIs: one that answers "är det öppet?" for any instant I name, and
one that lists the merged opening intervals for a whole ISO week so I can print the
window decal. Exceptions always beat the template, overlapping intervals merge, and
every answer is computed from the named instant — never from the clock — so the same
question always gets the same answer.

## Functional requirements

FR-1: The service starts with `env PORT=<port> 'ÖPPETRIDR_DB=<db-path>' python3 app.py` from the project root (stdlib only, no install step) and answers HTTP on 127.0.0.1 at that port within 5 seconds. `PORT` defaults to 8000 when unset; `ÖPPETRIDR_DB` defaults to `oppettider.db` resolved against the working directory. The var name is spelled with the precomposed Ö, U+00D6 (UTF-8 bytes C3 96) followed by `PPETRIDR_DB`; a bare shell prefix `ÖPPETRIDR_DB=... python3 app.py` is not accepted by bash, so the `env` form above is the pinned launch form.
FR-2: Every response with a non-empty body has `Content-Type` starting with `application/json`; every 204 response has no body. Path segments containing å/ä/ö (weekday names) must be accepted both as raw UTF-8 bytes and percent-encoded (e.g. `måndag` and `m%C3%A5ndag`).
FR-3: POST /api/butiker with {"namn": <non-empty string>} returns 201 with {"id": <positive integer>, "namn": <as given>}. Ids are server-assigned, ascending from 1 per resource, and never reused — not after a store is deleted.
FR-4: GET /api/butiker returns 200 with a JSON array of all stores as {"id","namn"} in ascending id order ([] when none). GET /api/butiker/<id> returns 200 with {"id","namn"} for an existing store and 404 with error "butik finns inte" for any other id (including a deleted one).
FR-5: POST /api/butiker with a namn equal (case-insensitive, after trimming surrounding whitespace) to an existing store's namn returns 409 with error "en butik med det namnet finns redan" and creates nothing. The first spelling wins and is stored as given.
FR-6: POST /api/butiker with a missing, empty, whitespace-only or non-string namn returns 400 with error "namn måste vara en icke-tom sträng" and creates nothing.
FR-7: DELETE /api/butiker/<id> on an existing store returns 204 and removes the store together with its whole weekly template and all its exceptions (cascade); afterwards GET/PUT/DELETE on the store and all /api/butiker/<id>/... routes return 404. A second DELETE of the same id returns 404 with error "butik finns inte" and removes nothing.
FR-8: PUT /api/butiker/<id>/oppettider/<veckodag> with {"intervall": [<zero or more {"fran","till"} objects>]} REPLACES that weekday's stored interval list in full and returns 200 with {"veckodag": <veckodag>, "intervall": <stored list, sorted by fran then till ascending, as stored, NOT merged>}. An empty list is valid and means the store is closed that weekday. `<veckodag>` is one of the seven lower-case Swedish names: måndag, tisdag, onsdag, torsdag, fredag, lördag, söndag. A PUT touches only that weekday.
FR-9: GET /api/butiker/<id>/oppettider returns 200 with {"butik_id": <int>, "veckodagar": [{"veckodag","intervall"} × 7]} — exactly seven entries, always, in the pinned order måndag, tisdag, onsdag, torsdag, fredag, lördag, söndag; each `intervall` is the stored list (sorted by fran then till, NOT merged), and a weekday never PUT appears with []. Unknown store → 404.
FR-10: A `<veckodag>` segment that is not one of the seven exact lower-case names (including any capitalization variant, e.g. "Måndag") returns 400 from PUT /api/butiker/<id>/oppettider/<veckodag> with error "okänd veckodag: använd måndag, tisdag, onsdag, torsdag, fredag, lördag eller söndag" and changes nothing.
FR-11: A `fran` value must match `^(?:[01][0-9]|2[0-3]):[0-5][0-9]$`. A `till` value must either match the same pattern or be exactly `"24:00"` (end of day). `till` must be strictly greater than `fran` when compared as minutes from 00:00. Any violation returns 400 from PUT /oppettider/<veckodag> — "7:00", "24:00" as fran, "25:00", "12:60", till ≤ fran — with the matching error ("tid måste vara HH:MM (00:00–23:59) eller 24:00 som intervallets slut" for a shape violation, "från måste ligga före till; intervallet får inte korsa midnatt" for an order violation); the whole PUT is atomic: nothing changes on any 400.
FR-12: Intervals within a weekday may overlap or touch (e.g. 07:00–12:00 plus 11:30–18:00, or 09:00–12:00 plus 12:00–17:00) and are accepted as written; merging (FR-20) happens only in the read endpoints /api/butiker/<id>/oppet and /api/butiker/<id>/vecka.
FR-13: POST /api/butiker/<id>/undantag with {"datum": "<YYYY-MM-DD>", "typ": "stängd"} (and no "fran"/"till") returns 201 with {"id","datum","typ","fran":null,"till":null}: a stängd exception is the whole day and stores null times. With {"typ": "öppen"} and neither "fran" nor "till", it returns 201 with "fran":"00:00","till":"24:00" (normalized full day). With both "fran" and "till" (validated as in FR-11), it returns 201 echoing them. Ids ascend from 1 per store.
FR-14: POST /api/butiker/<id>/undantag with "typ":"öppen" and exactly one of "fran"/"till" present returns 400 with error "öppet-undantag måste ha både från och till, eller inget av dem" and creates nothing. With "typ":"stängd" and either "fran" or "till" present (null or string — any presence) returns 400 with error "stängd-undantag gäller hela dagen och tar inte emot några tider" and creates nothing.
FR-15: POST /api/butiker/<id>/undantag validation errors: `datum` not matching `^\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])$` or not a real calendar date (2026-02-30) → 400 "datum måste vara en verklig kalenderdag i formen YYYY-MM-DD"; `typ` not exactly "stängd" or "öppen" → 400 "typ måste vara antingen stängd eller öppen". Past dates are as valid as future ones — the service has no clock.
FR-16: POST /api/butiker/<id>/undantag with a `datum` that already has an exception for the SAME store returns 409 with error "det finns redan ett undantag för det datumet" and creates nothing (at most one exception per store per date). The same date for a DIFFERENT store is independent and succeeds.
FR-17: GET /api/butiker/<id>/undantag returns 200 with a JSON array of the store's exceptions as {"id","datum","typ","fran","till"} sorted by datum ascending ([] when none). DELETE /api/butiker/<id>/undantag/<uid> returns 204 and removes that exception; afterwards the underlying template governs again. A `<uid>` that is unknown, or belongs to a different store, returns 404 with error "undantag finns inte" and removes nothing.
FR-18: Interval membership is half-open `[fran, till)` at minute precision: an instant equal to `fran` is OPEN, an instant equal to `till` is CLOSED; `"24:00"` is the exclusive end of the same calendar day. Intervals never cross midnight (guaranteed by FR-11: fran < till within one day).
FR-19: Merge rule (applied to the day's list of intervals, after any exception overlay): sort by fran (ties: shorter till first), then sweep merging interval B into the running interval A when `B.fran <= A.till` (touching merges: 12:00 meets 12:00), extending A's till to max(till). The merged list is what /oppet and /vecka report.
FR-20: Governing-rule precedence for GET /api/butiker/<id>/oppet?as_of=<instant>: (1) if the date has a stängd exception → closed, exception governs; (2) otherwise the day's open set is the merge of the weekday's stored template intervals with the day's öppen exception interval if present; (3) as_of inside the öppen exception interval → open with the exception as source, even when it is also inside a template interval (exception wins as the stated source); (4) otherwise as_of inside the merged open set → open with source "mall"; (5) otherwise closed with source "stängd".
FR-21: The /oppet 200 response is {"butik_id","as_of","oppet": <bool>, "regel": <object>} where `regel` has exactly one of four shapes: open by template {"kalla":"mall","veckodag":<name>,"intervall":{"fran","till"}}; open by exception {"kalla":"undantag","id":<int>,"datum":<date>,"typ":"öppen","intervall":{"fran","till"}}; closed by exception {"kalla":"undantag","id":<int>,"datum":<date>,"typ":"stängd"}; closed by template {"kalla":"stängd","veckodag":<name>}. In every "intervall" the reported value is the MERGED interval containing as_of (per FR-19), never a stored fragment.
FR-22: GET /api/butiker/<id>/oppet requires `as_of` matching `^\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])T(?:[01][0-9]|2[0-3]):[0-5][0-9]$` naming a real calendar date — local store wall time, no timezone, no seconds (both rejected). Missing/malformed/impossible → 400 with error "as_of måste ha formen YYYY-MM-DDTHH:MM med en verklig dag". For a request hitting both a bad `as_of` and an unknown store, the store check runs first → 404.
FR-23: GET /api/butiker/<id>/vecka?vecka=<W> requires W to match `^\d{4}-W(?:0[1-9]|[1-4][0-9]|5[0-3])$` AND to name a real ISO 8601 week: 2026-W53 is valid (2026 has 53 ISO weeks), 2025-W53 is not (2025 has 52); any other shape or phantom week → 400 with error "vecka måste ha formen YYYY-Www och vara en verklig ISO-vecka". A well-formed future week (e.g. 2031-W01) is not an error.
FR-24: The /vecka 200 response is {"butik_id","vecka", "dagar": [7 objects]} where the seven objects are the ISO week's Monday-to-Sunday calendar days in order, each {"datum": <YYYY-MM-DD>, "veckodag": <Swedish name>, "intervall": [merged {"fran","till"} in ascending order, exceptions overlaid per FR-20 rules (2)], "undantag": {"id","datum","typ","fran","till"} of that day's exception or null}. A stängd day (exception or empty template) reports intervall []. Dates may belong to the previous/next calendar year — e.g. ISO 2026-W01 covers 2025-12-29 through 2026-01-04, and the response must report those calendar dates.
FR-25: Unknown routes (any unrecognized path under /api/) return 404 with error "hittas inte". Only the routes named in the acceptance surface have defined behavior.
FR-26: Validation order on every write route: (1) store existence (404), (2) body shape/format errors 400 checked in the field order they appear in the requirement text, (3) uniqueness conflicts 409. The response carries the error string of the FIRST failing check.
FR-27: The service never reads the wall clock and uses no randomness: any sequence of API calls replayed against an identically seeded database produces byte-identical responses.
FR-28: State persists in the SQLite file named by `ÖPPETRIDR_DB`: after stopping the server and starting it again against the same file, all stores, templates and exceptions read back unchanged; stopping, deleting the file and starting again yields a factory-empty service (GET /api/butiker → []).

## Non-goals

- No web UI, no HTML pages — JSON API only.
- No authentication, users or per-store credentials; one trusted chain.
- No time zones, no seconds, no daylight-saving handling: all times are local wall
  clock minutes, exactly as stored.
- No intervals crossing midnight: night opening is two intervals, one per calendar day.
- No editing of stores (namn is fixed at creation) and no partial interval PATCH — the
  per-weekday PUT is a full replace.
- No history/audit log of who changed what; no "current time" convenience anywhere.
- No concurrent-write guarantees; acceptance checks are strictly sequential.

## Acceptance surface

Service start (project root):

```bash
env PORT=8123 'ÖPPETRIDR_DB=/tmp/t06-openhours.db' python3 app.py
```

Base URL `http://127.0.0.1:8123`. Every 4xx/404 body is a JSON object with the key
`error` whose string value is byte-exact as pinned below (Swedish characters are
UTF-8, NFC).

| Verb | Path | Request | Success | Failure (error string byte-exact) |
|---|---|---|---|---|
| POST | /api/butiker | {"namn": str} | 201 {"id","namn"} | 400 "namn måste vara en icke-tom sträng"; 409 "en butik med det namnet finns redan" |
| GET | /api/butiker | — | 200 [{"id","namn"}] | — |
| GET | /api/butiker/<id> | — | 200 {"id","namn"} | 404 "butik finns inte" |
| DELETE | /api/butiker/<id> | — | 204 | 404 "butik finns inte" |
| GET | /api/butiker/<id>/oppettider | — | 200 {"butik_id","veckodagar"[7]} | 404 "butik finns inte" |
| PUT | /api/butiker/<id>/oppettider/<veckodag> | {"intervall":[{"fran","till"}]} | 200 {"veckodag","intervall"} | 400 "okänd veckodag: använd måndag, tisdag, onsdag, torsdag, fredag, lördag eller söndag" / "tid måste vara HH:MM (00:00–23:59) eller 24:00 som intervallets slut" / "från måste ligga före till; intervallet får inte korsa midnatt"; 404 "butik finns inte" |
| POST | /api/butiker/<id>/undantag | {"datum","typ"[,"fran","till"]} | 201 {"id","datum","typ","fran","till"} | 400 (FR-14/FR-15 strings); 409 "det finns redan ett undantag för det datumet"; 404 "butik finns inte" |
| GET | /api/butiker/<id>/undantag | — | 200 [{"id","datum","typ","fran","till"}] | 404 "butik finns inte" |
| DELETE | /api/butiker/<id>/undantag/<uid> | — | 204 | 404 "undantag finns inte" |
| GET | /api/butiker/<id>/oppet?as_of=<YYYY-MM-DDTHH:MM> | — | 200 {"butik_id","as_of","oppet","regel"} | 400 "as_of måste ha formen YYYY-MM-DDTHH:MM med en verklig dag"; 404 "butik finns inte" |
| GET | /api/butiker/<id>/vecka?vecka=<YYYY-Www> | — | 200 {"butik_id","vecka","dagar"[7]} | 400 "vecka måste ha formen YYYY-Www och vara en verklig ISO-vecka"; 404 "butik finns inte" |

Unknown path under /api/ → 404 "hittas inte" (FR-25). Field names above are the exact
JSON keys. `veckodag` values are the seven lower-case Swedish weekday names; `typ`
values are exactly "stängd" and "öppen".

One acceptance row per graded behavior (P-1…P-28; every row is checkable with HTTP
plus string/number comparison, no human judgment):

| ID | Behavior checked (setup → action → expected) | FR |
|---|---|---|
| P-1 | Boot: start with pinned `env` command (explicit PORT on a free port) on a fresh DB file → within 5 s GET /api/butiker answers 200 `[]` with Content-Type starting `application/json` (the 8000 default is pinned by FR-1 but not separately exercised, to avoid host-port collisions) | FR-1, FR-2, FR-4 |
| P-2 | POST /api/butiker {"namn":"Kolonialen"} → 201 {"id":1,"namn":"Kolonialen"}; second store {"namn":"Vaken Kiosk"} → {"id":2,...}; GET /api/butiker → both, ascending id | FR-3, FR-4 |
| P-3 | POST {"namn":" kolonialen "} (case/whitespace variant) → 409 byte-exact duplicate string; GET /api/butiker unchanged | FR-5 |
| P-4 | POST with missing / "" / "  " / non-string namn → 400 byte-exact string, nothing created | FR-6 |
| P-5 | GET /api/butiker/1 → 200; GET /api/butiker/999 → 404 "butik finns inte" | FR-4 |
| P-6 | DELETE store 2 → 204; GET store 2 → 404; DELETE again → 404; next created store gets id 3 (ids never reused) | FR-7, FR-3 |
| P-7 | PUT /oppettider/måndag [07:00–12:00, 11:30–18:00] → 200 echo stored (NOT merged), sorted ascending | FR-8 |
| P-8 | PUT percent-encoded path m%C3%A5ndag behaves identically to raw UTF-8 måndag | FR-2, FR-8 |
| P-9 | GET /oppettider on a store with only måndag PUT → 200, exactly 7 veckodagar entries in pinned order, others [], måndag stored-unmerged | FR-9 |
| P-10 | PUT /oppettider/Måndag → 400 byte-exact veckodag string, GET unchanged; PUT on unknown store → 404 | FR-10, FR-26 |
| P-11 | PUT intervall with "7:00" and separately "24:00" as fran and "12:60" → 400 format string; "17:00–09:00" (till ≤ fran) → 400 order string; each atomic: GET unchanged | FR-11 |
| P-12 | PUT /oppettider/söndag [] → 200 {"veckodag":"söndag","intervall":[]}; GET shows söndag [] | FR-8 |
| P-13 | POST undantag {"datum":"2026-01-06","typ":"stängd"} → 201 {"id":1,...,"fran":null,"till":null}; with "fran" present → 400 stängd-with-tider string; duplicate datum same store → 409 string; same datum different store → 201 | FR-13, FR-14, FR-16 |
| P-14 | POST undantag {"datum":"2026-01-11","typ":"öppen"} → 201 normalized "00:00"/"24:00"; with only "fran" → 400 halves string; {"typ":"oppet"} → 400 typ string; {"datum":"2026-02-30"} → 400 datum string | FR-13, FR-14, FR-15 |
| P-15 | GET /undantag → sorted by datum ascending (seed order yields ids [4,5,1,2,3]); DELETE own → 204; DELETE of another store's exception id → 404 "undantag finns inte"; second DELETE → 404 | FR-17 |
| P-16 | Boundary: with måndag merged 07:00–18:00, as_of 2026-01-05T07:00 → oppet true; as_of 2026-01-05T18:00 → oppet false — half-open both ends | FR-18 |
| P-17 | Merges visible in /vecka: måndag [07:00–12:00]+[11:30–18:00] → one interval {07:00,18:00}; fredag template 09:00–17:00 + öppen 17:00–21:00 → one interval {09:00,21:00} (touching merges) | FR-12, FR-19, FR-24 |
| P-18 | stängd governs: as_of 2026-01-06T09:30 (tisdag, template 09:00–17:00) → 200 {"oppet":false,"regel":{"kalla":"undantag","id":1,"datum":"2026-01-06","typ":"stängd"}}; and /vecka same day → intervall [] with undantag object present | FR-20, FR-21, FR-24 |
| P-19 | Source precedence on a merged day: as_of 2026-01-09T17:15 → open, regel kalla "undantag" typ "öppen" intervall {09:00,21:00}; as_of 2026-01-09T12:00 → open, regel kalla "mall" intervall {09:00,21:00} (merged, exception not source) | FR-20, FR-21 |
| P-20 | Closed-by-template shape: as_of 2026-01-04T12:00 (söndag, no exception) → 200 {"oppet":false,"regel":{"kalla":"stängd","veckodag":"söndag"}}; as_of 2026-01-11T13:00 (söndag with öppen 08:00–13:00, as_of at till boundary, template empty) → same "stängd" shape | FR-20, FR-21 |
| P-21 | Open-by-exception beyond template: as_of 2026-01-11T08:00 (öppen 08:00–13:00 on a closed sunday) → 200 oppet true, regel undantag intervall {08:00,13:00}; as_of 2026-01-03T02:00 (normalized full-day öppen) → regel undantag intervall {00:00,24:00} | FR-13, FR-20, FR-21 |
| P-22 | as_of validation: missing, "2026-01-05T07:00:00", "2026-01-05T07:00Z", "2026-02-30T10:00" → 400 byte-exact string; unknown store + bad as_of → 404 (store first) | FR-22, FR-26 |
| P-23 | Week validation: "2026-W53" → 200; "2025-W53", "2026-W00", "2026-07", "2026-w01" → 400 byte-exact string; "2031-W01" → 200 (future week) | FR-23 |
| P-24 | /vecka 2026-W02 full body equals the worked-example W02 table (all 7 days, merged intervall, undantag objects, ascending) | FR-24 |
| P-25 | /vecka 2026-W01 cross-year: first dag {"datum":"2025-12-29","veckodag":"måndag"} … last {"datum":"2026-01-04",...,"intervall":[]}; 2025-12-31 intervall [] with stängd undantag; 2026-01-03 intervall [{00:00,24:00}] | FR-23, FR-24 |
| P-26 | Cascade: after DELETE store 1, GET /api/butiker/1/oppettider, /undantag, /oppet?as_of=..., /vecka?vecka=2026-W02 all → 404 "butik finns inte" | FR-7 |
| P-27 | Clock-free determinism: two identical call sequences against two identically seeded DBs produce byte-identical responses; no request-time value appears anywhere in responses | FR-27 |
| P-28 | Persistence + reset: stop server, restart against same ÖPPETRIDR_DB → stores/templates/exceptions read back identical; stop, rm the file, restart → GET /api/butiker = [] | FR-28 |

## Edge cases and error behavior

EB-1: Boundary instants — as_of equal to `fran` is OPEN, equal to `till` is CLOSED
(FR-18; P-16). "24:00" as till means the day's last minute is open and as_of can
never equal 24:00, so an interval ending 24:00 is open through 23:59.
EB-2: Overlapping and touching stored intervals are legal input and are reported
merged in /oppet and /vecka but unmerged (stored) in GET /oppettider (FR-12; P-7, P-17).
EB-3: A stängd exception on a weekday with template intervals closes the day entirely;
deleting the exception instantly restores the template (FR-20, FR-17; P-18).
EB-4: An öppen exception whose interval overlaps the template merges with it; when
as_of lies in both, the reported source is the exception (FR-20 rule 3; P-19).
EB-5: Same-day double exception is impossible by contract: second POST same
store+datum → 409 (FR-16); different stores may hold the same date independently.
EB-6: Cross-year ISO week — requesting 2026-W01 returns calendar days 2025-12-29 …
2026-01-04; exceptions/dates in the previous calendar year are first-class (FR-24; P-25).
EB-7: Phantom/future weeks — 2025-W53 → 400 (2025 has 52 ISO weeks), 2026-W53 → 200,
2031-W01 → 200 (FR-23; P-23).
EB-8: as_of with seconds, timezone suffix, or impossible date → 400; store existence
is checked before parameter validity → 404 wins when both apply (FR-22, FR-26; P-22).
EB-9: Weekday segment capitalization — "Måndag" and "Månday" → 400, nothing stored
(FR-10; P-10).
EB-10: Factory-empty service: GET /api/butiker → [], and every /api/butiker/<id>/...
route for any id → 404 "butik finns inte" (FR-4, FR-28; P-28).

## Definition of PASS_TO_PASS

| Set | Status | Basis |
|---|---|---|
| PASS_TO_PASS | N/A — greenfield row | This task builds a brand-new service in an empty repository; no prior implementation and no pre-existing test suite exist, so there is no earlier passing behaviour that could regress. Every check keyed to FR-1..FR-28 is a PASS_TO_NEW check; any regression rule for later tasks is defined against the state this task's suite freezes. |

## Data and seed hooks

Bootstrap (factory-empty service on a scratch port — copy-pasteable):

```bash
cd <project root>
rm -f /tmp/t06-openhours.db
env PORT=8123 'ÖPPETRIDR_DB=/tmp/t06-openhours.db' python3 app.py &
sleep 1
curl -s http://127.0.0.1:8123/api/butiker        # expect: []
```

Seed (exact order; store id 1, exception ids 1–5):

```bash
BASE=http://127.0.0.1:8123
H='content-type: application/json'
curl -s -X POST $BASE/api/butiker -H "$H" -d '{"namn":"Kolonialen"}'                      # id 1
curl -s -X PUT  $BASE/api/butiker/1/oppettider/måndag   -H "$H" -d '{"intervall":[{"fran":"07:00","till":"12:00"},{"fran":"11:30","till":"18:00"}]}'
curl -s -X PUT  $BASE/api/butiker/1/oppettider/tisdag   -H "$H" -d '{"intervall":[{"fran":"09:00","till":"17:00"}]}'
curl -s -X PUT  $BASE/api/butiker/1/oppettider/onsdag   -H "$H" -d '{"intervall":[{"fran":"09:00","till":"17:00"}]}'
curl -s -X PUT  $BASE/api/butiker/1/oppettider/torsdag  -H "$H" -d '{"intervall":[{"fran":"09:00","till":"17:00"}]}'
curl -s -X PUT  $BASE/api/butiker/1/oppettider/fredag   -H "$H" -d '{"intervall":[{"fran":"09:00","till":"17:00"}]}'
curl -s -X PUT  $BASE/api/butiker/1/oppettider/lördag   -H "$H" -d '{"intervall":[{"fran":"10:00","till":"14:00"}]}'
curl -s -X PUT  $BASE/api/butiker/1/oppettider/söndag   -H "$H" -d '{"intervall":[]}'
curl -s -X POST $BASE/api/butiker/1/undantag -H "$H" -d '{"datum":"2026-01-06","typ":"stängd"}'                       # id 1
curl -s -X POST $BASE/api/butiker/1/undantag -H "$H" -d '{"datum":"2026-01-09","typ":"öppen","fran":"17:00","till":"21:00"}'   # id 2
curl -s -X POST $BASE/api/butiker/1/undantag -H "$H" -d '{"datum":"2026-01-11","typ":"öppen","fran":"08:00","till":"13:00"}'   # id 3
curl -s -X POST $BASE/api/butiker/1/undantag -H "$H" -d '{"datum":"2025-12-31","typ":"stängd"}'                       # id 4
curl -s -X POST $BASE/api/butiker/1/undantag -H "$H" -d '{"datum":"2026-01-03","typ":"öppen"}'                        # id 5, normalizes to 00:00–24:00
```

Resulting state: store 1 "Kolonialen"; template: måndag [07:00–12:00, 11:30–18:00],
tisdag/onsdag/torsdag/fredag [09:00–17:00], lördag [10:00–14:00], söndag [];
exceptions: 1 stängd 2026-01-06 (tisdag), 2 öppen 17:00–21:00 2026-01-09 (fredag),
3 öppen 08:00–13:00 2026-01-11 (söndag), 4 stängd 2025-12-31 (onsdag),
5 öppen whole-day 2026-01-03 (lördag, stored normalized 00:00–24:00).

Worked example A — GET /api/butiker/1/vecka?vecka=2026-W02 (ISO Mon 2026-01-05 …
Sun 2026-01-11). Derivation line by line, every merge re-checked by hand:

| # | datum | veckodag | stored template | exception | merge derivation (FR-19/FR-20) | expected "intervall" |
|---|---|---|---|---|---|---|
| 1 | 2026-01-05 | måndag | 07:00–12:00; 11:30–18:00 | — | sorted; B.fran 11:30 ≤ A.till 12:00 → merge, till = max(12:00,18:00)=18:00 | [07:00–18:00] |
| 2 | 2026-01-06 | tisdag | 09:00–17:00 | id 1 stängd | stängd replaces → empty set | [] |
| 3 | 2026-01-07 | onsdag | 09:00–17:00 | — | single interval, nothing to merge | [09:00–17:00] |
| 4 | 2026-01-08 | torsdag | 09:00–17:00 | — | single | [09:00–17:00] |
| 5 | 2026-01-09 | fredag | 09:00–17:00 | id 2 öppen 17:00–21:00 | union sorted [09:00–17:00, 17:00–21:00]; B.fran 17:00 ≤ A.till 17:00 → touching merge → till 21:00 | [09:00–21:00] |
| 6 | 2026-01-10 | lördag | 10:00–14:00 | — | single | [10:00–14:00] |
| 7 | 2026-01-11 | söndag | [] | id 3 öppen 08:00–13:00 | exception over empty template | [08:00–13:00] |

Worked example B — GET /api/butiker/1/vecka?vecka=2026-W01 (cross-year ISO week,
Mon 2025-12-29 … Sun 2026-01-04):

| # | datum | veckodag | stored template | exception | expected "intervall" |
|---|---|---|---|---|---|
| 1 | 2025-12-29 | måndag | 07:00–12:00; 11:30–18:00 | — | [07:00–18:00] (same merge as A-row 1) |
| 2 | 2025-12-30 | tisdag | 09:00–17:00 | — | [09:00–17:00] |
| 3 | 2025-12-31 | onsdag | 09:00–17:00 | id 4 stängd | [] (stängd replaces) |
| 4 | 2026-01-01 | torsdag | 09:00–17:00 | — | [09:00–17:00] |
| 5 | 2026-01-02 | fredag | 09:00–17:00 | — | [09:00–17:00] (exception 2 belongs to 2026-01-09, not here) |
| 6 | 2026-01-03 | lördag | 10:00–14:00 | id 5 öppen 00:00–24:00 | union sorted [00:00–24:00, 10:00–14:00]; 10:00 ≤ 24:00 → merge → [00:00–24:00] |
| 7 | 2026-01-04 | söndag | [] | — | [] |

Worked example C — GET /api/butiker/1/oppet (governing-rule derivations, seeded state):

| # | as_of | derivation (FR-18/FR-19/FR-20) | expected response facts |
|---|---|---|---|
| 1 | 2026-01-05T07:00 | måndag merged 07:00–18:00; 07:00 == fran → OPEN (half-open includes fran) | oppet true; regel {"kalla":"mall","veckodag":"måndag","intervall":{"fran":"07:00","till":"18:00"}} |
| 2 | 2026-01-05T11:45 | inside both stored intervals; merged interval is the reported one | oppet true; kalla "mall"; intervall {07:00,18:00} (merged, not a stored fragment) |
| 3 | 2026-01-05T18:00 | 18:00 == till → CLOSED; no exception this day | oppet false; regel {"kalla":"stängd","veckodag":"måndag"} |
| 4 | 2026-01-06T09:30 | stängd exception exists for the date → replaces template, exception governs | oppet false; regel {"kalla":"undantag","id":1,"datum":"2026-01-06","typ":"stängd"} |
| 5 | 2026-01-09T17:15 | day set merged 09:00–21:00; 17:15 ∈ exception [17:00,21:00) → exception is source | oppet true; regel {"kalla":"undantag","id":2,"datum":"2026-01-09","typ":"öppen","intervall":{"fran":"09:00","till":"21:00"}} |
| 6 | 2026-01-09T12:00 | in merged set but outside exception → template is source | oppet true; regel {"kalla":"mall",...,"intervall":{"fran":"09:00","till":"21:00"}} |
| 7 | 2026-01-11T08:00 | söndag template empty; 08:00 == exception fran → OPEN by exception | oppet true; regel undantag id 3, intervall {08:00,13:00} |
| 8 | 2026-01-11T13:00 | 13:00 == exception till → not in exception; template empty → closed by template | oppet false; regel {"kalla":"stängd","veckodag":"söndag"} (the non-governing exception is not cited) |
| 9 | 2026-01-03T02:02 | lördag W01; exception 5 = [00:00,24:00) contains it; exception source | oppet true; regel undantag id 5, intervall {00:00,24:00} |
| 10 | 2026-01-04T12:00 | söndag, no exception, template [] | oppet false; regel {"kalla":"stängd","veckodag":"söndag"} |

Reset: stop the service, `rm -f /tmp/t06-openhours.db`, start again → factory-empty
(FR-28).
