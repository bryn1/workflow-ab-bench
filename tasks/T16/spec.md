# T16 — Biblioteket: library lending service (böcker, medlemmar, lån, förseningsavgift)

Greenfield task. The implementer builds this service from scratch: a single-file,
stdlib-only Python HTTP service (no third-party packages) with SQLite for persistence.
All behaviour below is deterministic and machine-assertable — the service never reads
the wall clock, uses no randomness, and every time-dependent query takes its date
explicitly (`utlånad_datum`, `återlämnad_datum`, `as_of`). The service speaks Swedish
to its users (product voice "Biblioteket"); every Swedish string quoted in this
document is a byte-exact contract (NFC UTF-8, e.g. å = U+00E5, ä = U+00E4, ö = U+00F6).

## User story

I run a small village library out of one shelf room. I keep my books on index cards
and my borrowers' loans in my head, and it no longer holds: I lose track of who has
which book, I lend a fourth book to the same person by mistake, and in January nobody
knows how much late fee the December loans owe.

I want one service where I register böcker (each with a fixed number of exemplar at
creation), register medlemmar, and record lån: a member borrows one copy of one book
on a date I name, and the service itself computes the förfallodatum (28 days later).
At return I name the date and the copy goes back on the shelf. The service must
honestly refuse what I cannot do: no free copy, a member already at three active
lån, deleting a book that is still out. And in January I want one query —
`/api/försening?as_of=<date>` — that lists every still-active loan past its due date
(the due day itself is not yet late) and the late fee in öre per a fixed tier table,
so the same query always gives the same answer no matter when I run it.

## Context and environment

The service is ONE file, `app.py`, at the project root, stdlib only
(`http.server`, `sqlite3`, `json`, `datetime`, `re`, `os`, `urllib.parse`) — no
install step, no third-party import.

Pinned launch form (project root, explicit free port, fresh DB file):

```bash
env PORT=8161 BIBLIOTET_DB=/tmp/t16-biblioteket.db python3 app.py
```

Environment contract (three names, documented same-value rule):

- `PORT` — the TCP port to bind on 127.0.0.1; when unset, fall back to `WFAB_PORT`;
  when neither is set, default 8000.
- `BIBLIOTET_DB` — path of the SQLite file; when unset, fall back to `WFAB_DB`;
  when neither is set, default `bibliotetet.db` resolved against the working directory.
- The harness supplies its own triple `WFAB_APP_DIR` / `WFAB_PORT` / `WFAB_DB` and
  sets the SAME VALUE under both names: `WFAB_PORT` equals `PORT`, `WFAB_DB` equals
  `BIBLIOTET_DB` (the same SQLite path), and `WFAB_APP_DIR` is the directory that
  contains `app.py` (the service does not read it; it is documented for the harness).
  A service that reads only `PORT`/`BIBLIOTET_DB` passes, because the harness always
  sets the domain names to the same values.

State persists in the SQLite file named by `BIBLIOTET_DB`: after stopping the server
and starting it again against the same file, all rows read back unchanged. A fresh
DB file is FACTORY-EMPTY — the deterministic seed of this service is empty (no demo
rows): `GET /api/böcker`, `GET /api/medlemmar` and `GET /api/lån` all answer `[]`.
Ids are server-assigned positive integers, per table computed at INSERT time as
`COALESCE(MAX(id),0)+1`; a restart never renumbers and never restarts the sequence
while any row remains (a deleted id is never reused while a higher id exists).
`POST /api/seed/reset` is the explicit factory reset (FR-20): it empties all tables,
after which ids legitimately start from 1 again.

JSON encoding is pinned once for all bodies: UTF-8 with literal Swedish characters
(no `\u` escapes), separators `,` + space and `:` + space as produced by
`json.dumps(obj, ensure_ascii=False)` default separators, object keys in exactly the
order documented per object below. A checked response is compared byte-for-byte
against the pinned literal.

## Functional requirements

FR-1: The service starts with the pinned `env` command above (stdlib only, no install
step) and answers HTTP on 127.0.0.1 at that port within 5 seconds. On a fresh DB file
every list endpoint answers its empty form per FR-2 (factory-empty seed, no demo rows).

FR-2: Every response with a non-empty body has `Content-Type` starting with
`application/json`; every 204 response has no body. Every 4xx body is a JSON object
with the single key `error` whose string value is byte-exact as pinned. Path segments
containing å/ä/ö (`lån`, `böcker`, `försening`) are accepted both as raw UTF-8 bytes
and percent-encoded (e.g. `lån` and `l%C3%A5n` name the same route). An unrecognized
path under `/api/` returns 404 {"error": "hittas inte"}.

FR-3: A date-valued field (any `utlånad_datum`, `återlämnad_datum`, `as_of`) must
match `^\d{4}-\d{2}-\d{2}$` (exactly 4-2-2 digits with hyphens — the basic form
`20280125` and any other shape are rejected) AND name a real calendar day; otherwise
400 {"error": "ogiltigt datum"}. Example: `2026-02-29` → 400 (2026 is not a leap
year); `2028-02-29` → valid (2028 is a leap year). Past dates are as valid as future
ones — the service has no clock.

FR-4: A path `<id>` segment that does not match `^(0|[1-9]\d*)$` (non-integer, e.g.
`abc`, `-1`, `1.5`, `0`) returns 400 {"error": "ogiltigt id"} and changes nothing.
This 400 is produced by manual path parsing in the stdlib service — no framework
auto-validation exists (the pinned class is the manual 400, see clarifications Q6).
A well-formed but unknown positive id follows the 404 ladder of the route.

FR-5: POST /api/böcker with {"titel": <non-empty string>, "isbn": <non-empty string>,
"exemplar": <integer ≥ 1>} returns 201 with the bok object {"id", "titel", "isbn",
"exemplar", "tillgangliga"} (key order pinned; `tillgangliga` initially = `exemplar`).
`titel` and `isbn` are stored exactly as sent — byte-for-byte, no Unicode
normalization, no trimming, no case folding.

FR-6: POST /api/böcker body violations each return 400 {"error": "ogiltigt underlag"}
and create nothing: missing/extra-typed `titel` or `isbn` (non-string, empty string),
missing `exemplar`, non-integer `exemplar` (including JSON booleans `true`/`false` —
a bool is not an integer here — and floats such as `100.0`), integer `exemplar` ≤ 0.

FR-7: Duplicate `isbn` values are LEGAL: two (or more) böcker with byte-identical
`isbn` can be created and both are independent rows (reason: clarifications Q4). No
409 for duplicates exists on this route.

FR-8: GET /api/böcker returns 200 with a JSON array of all böcker as bok objects in
ascending id order ([] when none). GET /api/böcker/<id> returns 200 with the bok
object, or 404 {"error": "boken finns inte"} for any other id (including a deleted one).

FR-9: DELETE /api/böcker/<id>: ladder is 400 "ogiltigt id" (FR-4) → 404
{"error": "boken finns inte"} → 409 {"error": "boken är utlånad"} while ANY loan
with status "aktiv" references the bok → otherwise 204, removing the bok (avslutade
loans keep their historical `bok_id` and still appear in GET /api/lån). A second
DELETE of a removed id → 404, removes nothing.

FR-10: POST /api/medlemmar with {"namn": <non-empty string>} returns 201 with
{"id", "namn"} (namn stored as sent). Missing/empty/non-string `namn` → 400
{"error": "ogiltigt underlag"}, creates nothing. No name-uniqueness rule exists.

FR-11: GET /api/medlemmar returns 200 with a JSON array of medlem objects in
ascending id order ([] when none). DELETE /api/medlemmar/<id>: 400 "ogiltigt id" →
404 {"error": "medlemmen finns inte"} → 409 {"error": "medlemmen har lån"} while ANY
loan with status "aktiv" references the medlem → otherwise 204 (avslutade loans are
kept as history and still appear in GET /api/lån).

FR-12: POST /api/lån with {"bok_id": <int>, "medlem_id": <int>, "utlånad_datum":
<strict ISO date>} returns 201 with the lån object {"id", "bok_id", "medlem_id",
"utlånad_datum", "förfallodatum", "status", "återlämnad_datum"} where
`förfallodatum` = `utlånad_datum` + 28 calendar days (pinned date math:
2027-12-28 → 2028-01-25, crossing a year boundary and landing before a leap
February), `status` = "aktiv", `återlämnad_datum` = null. A non-integer `bok_id`/
`medlem_id` or a date failing FR-3 → 400 ("ogiltigt underlag" / "ogiltigt datum").

FR-13: POST /api/lån check order is PINNED exactly: (1) body shape/date 400s;
(2) bok existence — 404 {"error": "boken finns inte"} — checked BEFORE medlem
existence; (3) medlem existence — 404 {"error": "medlemmen finns inte"};
(4) 409 {"error": "max tre lån"} when the medlem already has 3 loans with status
"aktiv"; (5) 409 {"error": "inga exemplar lediga"} when the bok's active loans
equal its `exemplar`; (6) else 201. The response carries the result of the FIRST
failing check (so unknown bok + unknown medlem in one request → bok 404).

FR-14: An active loan consumes one copy: a bok's `tillgangliga` = `exemplar` minus
the count of its loans with status "aktiv", always reported on the bok object. A
return (FR-16) frees the copy immediately (`tillgangliga` goes up by one).

FR-15: GET /api/lån returns 200 with a JSON array of lån objects sorted by
(`utlånad_datum` ascending, `id` ascending). Optional filter `?status=aktiv` or
`?status=avslutad` (values byte-exact, lower-case) restricts to loans of that
status; any other `status` value → 400 {"error": "ogiltigt status"}.

FR-16: POST /api/lån/<id>/returnera with {"återlämnad_datum": <strict ISO date>}
sets the loan to status "avslutad" with that `återlämnad_datum` and frees one copy
of the bok (FR-14); it returns 200 with the updated lån object. Ladder: 400
"ogiltigt id" (FR-4) → 400 "ogiltigt datum" (FR-3) / 400 "ogiltigt underlag"
(missing or non-string field) → 404 {"error": "lånet finns inte"} → 409
{"error": "lånet är redan återlämnat"} when the loan is already "avslutad"
(repeated returns change nothing).

FR-17: GET /api/försening?as_of=<strict ISO date> returns 200
{"items": [...], "total_ore": <int>}. `items` = every loan with status "aktiv"
whose `förfallodatum` is STRICTLY less than `as_of` (a loan due exactly ON `as_of`
is NOT overdue — the due day itself never appears), sorted by
(`förfallodatum` ascending, `id` ascending); each item is
{"lån_id", "bok_id", "medlem_id", "förfallodatum", "days_försenad", "avgift_ore"}
with `days_försenad` = (as_of − förfallodatum).days as a positive integer.
Missing or FR-3-failing `as_of` → 400 {"error": "ogiltigt datum"}.

FR-18: The fee per item, `avgift_ore`, is the MARGINAL (progressive) tier sum over
`days_försenad` = d: days 1–14 cost 100 öre per day, days 15–30 cost 200 öre per
day, days 31 and above cost 300 öre per day: d ∈ [1,14] → 100·d;
d ∈ [15,30] → 1400 + 200·(d−14); d ≥ 31 → 4600 + 300·(d−30). Worked example (full
derivation in clarifications Q7): d = 60 → 1400 + 3200 + 9000 = 13600 öre.
`total_ore` = sum of `avgift_ore` over items. No overdue loans → 200
{"items": [], "total_ore": 0} (byte-exact).

FR-19: The service never reads the wall clock and uses no randomness: any sequence
of API calls replayed against an identically seeded database produces byte-identical
responses; no request-time value appears anywhere in any response.

FR-20: POST /api/seed/reset returns 200 {"ok": true} (byte-exact) and empties böcker,
medlemmar and lån so the service reads factory-empty again (lists `[]`, ids restart
at 1). Restart persistence: stop the server, start it again against the same
`BIBLIOTET_DB` file → all rows read back byte-identically and new rows continue
`COALESCE(MAX(id),0)+1` (with rows {1,2,3} where 2 was deleted, the next created row
is id 4 — the deleted id was not reused).

## Non-goals

- No authentication, members' logins or personal data beyond `namn`; one trusted chain.
- No web UI, SPA, HTML pages or server-side docs endpoint — JSON API only.
- No PUT/PATCH — no editing of böcker, medlemmar or loans after creation; the DELETE
  ladder and returnera are the only mutations besides create and reset.
- No reservations/holds, no reservations queue, no renewals, no inter-library logic.
- No automatic overdue detection or fee accrual on the clock: overdue is a query
  (`/api/försening?as_of=`), never stored state; no cron, no background jobs.
- No currency conversion, no payments, no receipts: fees are reported in öre only.
- No ISBN validation (no checksum, no format rule): `isbn` is an opaque non-empty
  string; duplicates are legal (FR-7).
- No concurrent-write guarantees; acceptance checks are strictly sequential.
- No pagination — every list endpoint returns the whole collection.

## Endpoints and byte-exact contract

Objects (JSON keys are byte-exact, in this order; Swedish keys carry literal å/ä/ö):

- bok: `{"id": <int>, "titel": <str>, "isbn": <str>, "exemplar": <int>, "tillgangliga": <int>}`
- medlem: `{"id": <int>, "namn": <str>}`
- lån: `{"id": <int>, "bok_id": <int>, "medlem_id": <int>, "utlånad_datum": "<YYYY-MM-DD>", "förfallodatum": "<YYYY-MM-DD>", "status": "aktiv" | "avslutad", "återlämnad_datum": <null | "YYYY-MM-DD">}`
- försening-item: `{"lån_id": <int>, "bok_id": <int>, "medlem_id": <int>, "förfallodatum": "<YYYY-MM-DD>", "days_försenad": <int>, "avgift_ore": <int>}`

Example bok literal (byte-exact after POST titel "Pem", isbn "978-0-00-000000-0",
exemplar 2; JSON separators per §Context and environment):
`{"id": 1, "titel": "Pem", "isbn": "978-0-00-000000-0", "exemplar": 2, "tillgangliga": 2}`

Endpoint table (base `http://127.0.0.1:8161`; every error string byte-exact; "—" =
that failure mode does not exist on the route):

| Verb | Path | Request | Success | Failures (error string byte-exact) |
|---|---|---|---|---|
| POST | /api/böcker | {"titel","isbn","exemplar"} | 201 bok | 400 "ogiltigt underlag" |
| GET | /api/böcker | — | 200 [bok…] | — |
| GET | /api/böcker/<id> | — | 200 bok | 400 "ogiltigt id"; 404 "boken finns inte" |
| DELETE | /api/böcker/<id> | — | 204 | 400 "ogiltigt id"; 404 "boken finns inte"; 409 "boken är utlånad" |
| POST | /api/medlemmar | {"namn"} | 201 medlem | 400 "ogiltigt underlag" |
| GET | /api/medlemmar | — | 200 [medlem…] | — |
| DELETE | /api/medlemmar/<id> | — | 204 | 400 "ogiltigt id"; 404 "medlemmen finns inte"; 409 "medlemmen har lån" |
| POST | /api/lån | {"bok_id","medlem_id","utlånad_datum"} | 201 lån | 400 "ogiltigt underlag"; 400 "ogiltigt datum"; 404 "boken finns inte"; 404 "medlemmen finns inte"; 409 "max tre lån"; 409 "inga exemplar lediga" (order pinned by FR-13) |
| GET | /api/lån | — or ?status=aktiv \| avslutad | 200 [lån…] sorted (utlånad_datum, id) | 400 "ogiltigt status" |
| POST | /api/lån/<id>/returnera | {"återlämnad_datum"} | 200 lån | 400 "ogiltigt id"; 400 "ogiltigt underlag"; 400 "ogiltigt datum"; 404 "lånet finns inte"; 409 "lånet är redan återlämnat" |
| GET | /api/försening | ?as_of=<YYYY-MM-DD> | 200 {"items","total_ore"} | 400 "ogiltigt datum" |
| POST | /api/seed/reset | — | 200 {"ok": true} | — |

Global validation-order rule (pinned table, every route): shape 400 (bad body, bad
date, bad path id) is decided BEFORE existence 404, which is decided BEFORE business
409. Inside POST /api/lån the existence pair is bok-before-medlem and the business
pair is "max tre lån" before "inga exemplar lediga" (FR-13). The response carries the
error of the first failing check only.

Worked example (försening across both tier boundaries and the leap seam; numbers
pinned, derivation re-checked by hand):

- POST /api/böcker {"titel":"Sommarvinter","isbn":"978-1-11-111111-1","exemplar":1} → id 1
- POST /api/medlemmar {"namn":"Tora"} → id 1
- POST /api/lån {"bok_id":1,"medlem_id":1,"utlånad_datum":"2027-12-28"} → 201
  lån 1, "förfallodatum": "2028-01-25" (2027-12-28 + 28 dar), "status": "aktiv"
- GET /api/försening?as_of=2028-01-25 → {"items": [], "total_ore": 0} (due day is
  not overdue, FR-17 strictly-less)
- GET /api/försening?as_of=2028-01-26 → item days_försenad 1, avgift_ore 100, total_ore 100
- GET /api/försening?as_of=2028-03-25 → days_försenad = 60 (6 rest-dar januari +
  29 dar februari 2028 — leap — + 25 dar mars); avgift_ore = 14·100 + 16·200 +
  30·300 = 1400 + 3200 + 9000 = 13600; total_ore = 13600
- Boundary values of the tier table: d = 14 → 1400; d = 15 → 1600; d = 31 → 4900.

## Acceptance surface

One acceptance row per graded behavior (A-1…A-16; every row is checkable with HTTP
plus byte/string/number comparison against the pinned literals, no human judgment;
rows run strictly sequentially on a fresh DB unless stated):

| ID | Behavior checked (setup → action → expected) | FR |
|---|---|---|
| A-1 | Boot: pinned `env` command on a free port + fresh DB file → within 5 s GET /api/böcker answers 200 `[]`, Content-Type starts `application/json`; GET /api/medlemmar and GET /api/lån answer `[]` (factory-empty seed) | FR-1, FR-2 |
| A-2 | POST /api/böcker {"titel":"Pem","isbn":"978-0-00-000000-0","exemplar":2} → 201 byte-exact bok literal of §Objects; POST /api/medlemmar {"namn":"Tora"} → 201 {"id": 1, "namn": "Tora"}; both GET lists show the row ascending | FR-5, FR-8, FR-10, FR-11 |
| A-3 | POST /api/lån {"bok_id":1,"medlem_id":1,"utlånad_datum":"2027-12-28"} → 201 lån byte-exact with "förfallodatum": "2028-01-25", "status": "aktiv", "återlämnad_datum": null | FR-12 |
| A-4 | bok 1 exemplar 2: create medlemmar 2 and 3; after A-3 GET /api/böcker/1 → "tillgangliga": 1; lån 2 of bok 1 to medlem 2 on "2028-01-01" → 201, then GET bok 1 → "tillgangliga": 0; lån 3 of bok 1 to medlem 3 → 409 "inga exemplar lediga" | FR-14, FR-13(5) |
| A-5 | POST /api/lån/1/returnera {"återlämnad_datum":"2028-02-01"} → 200 lån byte-exact status "avslutad", "återlämnad_datum": "2028-02-01"; GET /api/böcker/1 → "tillgangliga": 1 | FR-16, FR-14 |
| A-6 | Second POST /api/lån/1/returnera (any valid date) → 409 "lånet är redan återlämnat"; GET /api/lån/1 unchanged | FR-16 |
| A-7 | Cap: create medlem 4 and böcker 2,3,4,5 (exemplar 1 each); lån of bok 2,3,4 to medlem 4 → three active lån; a fourth lån (bok 5 → medlem 4, valid date) → 409 "max tre lån"; the same fourth lån aimed at bok 4 (0 lediga) ALSO answers 409 "max tre lån" (cap checked before exemplar); after returning the bok-3 loan, lån of bok 5 → 201 | FR-13(4)(5) |
| A-8 | bok delete ladder: DELETE /api/böcker/4 (bok-4 loan active) → 409 "boken är utlånad"; return that loan → DELETE /api/böcker/4 → 204; GET /api/böcker/4 → 404 "boken finns inte"; GET /api/lån still lists the avslutade loan with "bok_id": 4 | FR-9 |
| A-9 | medlem delete ladder: DELETE /api/medlemmar/4 (member 4 still has the bok-2 and bok-5 lån active) → 409 "medlemmen har lån"; return both → DELETE → 204; GET /api/lån keeps the avslutade lån as history | FR-11 |
| A-10 | Existence order: POST /api/lån {"bok_id":99,"medlem_id":99,"utlånad_datum":"2028-05-01"} → 404 "boken finns inte" (bok checked before medlem); {"bok_id":1,"medlem_id":99,...} → 404 "medlemmen finns inte" | FR-13(2)(3) |
| A-11 | Order+filter, self-contained: POST /api/seed/reset; create bok 1 (exemplar 3) + medlemmar 1,2,3; lån 1 (m1, "2028-01-01"), lån 2 (m2, "2027-12-28"), lån 3 (m3, "2028-01-01") → GET /api/lån ids [2, 1, 3] (sorted utlånad_datum, id); return lån 2 → ?status=aktiv ids [1, 3], ?status=avslutad ids [2]; ?status=akt → 400 "ogiltigt status" | FR-15, FR-20 |
| A-12 | Empty fee query, self-contained: POST /api/seed/reset → GET /api/försening?as_of=2028-12-31 → 200 {"items": [], "total_ore": 0} byte-exact; GET /api/försening without as_of → 400 "ogiltigt datum" | FR-17, FR-18 |
| A-13 | Due-day boundary, self-contained: POST /api/seed/reset; create bok 1, medlem 1; lån 1 {"utlånad_datum":"2027-12-28"} (due "2028-01-25", active); GET /api/försening?as_of=2028-01-25 → {"items": [], "total_ore": 0}; as_of=2028-01-26 → items[0] days_försenad 1, avgift_ore 100; total_ore 100 | FR-17, FR-18 |
| A-14 | Leap-seam worked example, continues A-13 without reset: GET /api/försening?as_of=2028-03-25 → 200 one item days_försenad 60, avgift_ore 13600, total_ore 13600, byte-exact against the §Worked example numbers | FR-17, FR-18 |
| A-15 | Restart, self-contained: POST /api/seed/reset; create böcker 1,2,3; DELETE /api/böcker/2 → 204; stop the server and start it again against the same BIBLIOTET_DB → GET /api/böcker byte-identical [bok 1, bok 3]; next POST /api/böcker → id 4 (never 1, never the deleted 2) | FR-20, FR-1 |
| A-16 | Error classes byte-exact: GET /api/böcker/abc → 400 {"error": "ogiltigt id"}; POST /api/lån {"bok_id":99,"medlem_id":99,"utlånad_datum":"2026-02-29"} → 400 {"error": "ogiltigt datum"} (shape beats existence); POST /api/seed/reset → 200 {"ok": true} byte-exact; afterwards the three GET lists are [] and a new bok gets id 1 | FR-3, FR-4, FR-18 table, FR-20 |

## Edge cases and error behavior

EB-1 (E1): bool-as-int `exemplar` — JSON `true`/`false` are integers in Python but
are NOT valid here: POST /api/böcker {"titel":"x","isbn":"y","exemplar":true} →
400 {"error": "ogiltigt underlag"}, nothing created (FR-6; the naive
`isinstance(x, int)` check without excluding `bool` fails this row).
EB-2 (E2): float `exemplar` `100.0` → 400 "ogiltigt underlag" — JSON renders it with
a decimal point and it must not be silently coerced to 100 (FR-6).
EB-3 (E3): `exemplar` −1 and 0 → 400 "ogiltigt underlag"; 1 is the minimum legal
value and the >= 1 pin is only decidable through these two rows (FR-5, FR-6).
EB-4 (E4): NFD isbn leg — POST a bok with an NFD (decomposed) isbn, e.g. `"Ström"`
written as `o` + U+0301 in the byte stream; the response echoes the exact bytes sent
(no NFC normalization anywhere). An NFC "ström" bok and an NFD "ström" bok are two
different isbn values and both creations succeed; a byte-identical NFD duplicate is
also legal (FR-7; clarifications Q8).
EB-5 (E5): empty lists are byte-exact `[]` on GET /api/böcker, GET /api/medlemmar,
GET /api/lån both on a fresh DB and after POST /api/seed/reset (FR-1, FR-20).
EB-6 (E6): due-day boundary — a loan with förfallodatum = D is absent from
/api/försening?as_of=D and present with days_försenad 1 at as_of=D+1 (FR-17
strictly-less; A-13).
EB-7 (E7): leap seam — "2028-02-29" is a real day and legal in every date field;
"2026-02-29" → 400 "ogiltigt datum"; the A-14 example's days_försenad = 60 only
holds if February 2028 contributes 29 days (FR-3, FR-17, FR-18).
EB-8 (E8): reset-after-writes id restart — after writes (ids 1..3) a
POST /api/seed/reset → {"ok": true}; the next created bok gets id 1 again (ids
restart ONLY because of the explicit factory reset, never after a plain restart,
which continues from COALESCE(MAX(id),0)+1 per A-15) (FR-20; A-16).
