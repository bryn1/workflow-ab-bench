# T07 — Snittberäknaren: weighted grade-point service with credit weights and ranking

Greenfield task. The implementer builds this service from scratch: stdlib-only Python
HTTP (no third-party packages) with SQLite for persistence. The service reads the `PORT`
environment variable (default 8000). All behaviour below is deterministic and
machine-assertable — no wall-clock reads, no randomness, no human judgment. The grade
point table in FR-13 is invented by this document and pinned by it; it makes no claim
about any real-world grading system.

## User story

I study and there is one question every semester boils down to: what is MY number?
Raw grade letters do not add up, and subjects are not equally heavy — a three-week
course should not move the average as much as a full-year one. My club runs study
groups and we keep promising each other "we'll compute it properly this time", which
always ends in a napkin.

As a student I want a small service, "Snittberäknaren", where I register pupils,
register subjects with a credit weight (hp), hand out grades, and get back the weighted
mean per pupil: each grade is worth fixed points, each grade counts proportionally to
the subject's hp, and the result is the same to the last decimal for everyone who
replays the same data. I also want a ranking of all pupils, highest mean first, with
ties broken by rule and never by luck, a per-subject "godkänd" cut-off, and honest
semantics when a grade is deleted, changed, or never entered. The service speaks
Swedish to its users (product copy: "Snittberäknaren"); the API contract below is what
gets built.

## Functional requirements

FR-1: Running `python3 app.py` from the repo root starts the service listening on the TCP port named in env var `PORT` (default 8000 when `PORT` is unset); it answers HTTP requests sent to 127.0.0.1 at that port within 5 seconds of launch.
FR-2: All state persists in a SQLite file whose path comes from the `SNITT_DB` environment variable (default `snitt.db` resolved against the working directory); the service is implemented with the Python 3 standard library only and needs no install step.
FR-3: Every non-empty response has `Content-Type: application/json`; a successful DELETE is 204 with no body.
FR-4: POST /api/elev with JSON body {"name": <non-empty string>} creates a pupil and returns 201 with {"id": <server-assigned positive integer>, "name": <as given>}; ids are assigned 1,2,3,... in creation order.
FR-5: GET /api/elev returns 200 with a JSON array of every current pupil as {"id","name"} in ascending id order, and [] before any pupil exists.
FR-6: POST /api/elev with a name equal to an existing pupil's name (case-insensitive, after trimming surrounding whitespace) returns 409 and creates nothing; the stored name keeps the first spelling exactly as it was given.
FR-7: POST /api/elev with a missing, empty, whitespace-only or non-string name returns 400 and creates nothing.
FR-8: DELETE /api/elev/<id> on an existing pupil returns 204 and removes the pupil together with every grade row of that pupil (the pupil then disappears from GET /api/elev, from GET /api/ranking, and GET /api/elev/<id>/betyg and GET /api/elev/<id>/snitt for that id return 404); DELETE for an unknown id returns 404 and removes nothing.
FR-9: POST /api/amne with {"name": <non-empty string>, "hp": <integer 1..6>} creates a subject and returns 201 with {"id","name","hp"}; ids are assigned 1,2,3,... in creation order.
FR-10: POST /api/amne returns 400 and creates nothing when the name is missing, empty, whitespace-only or non-string, or when hp is missing, a JSON boolean, a non-integer number, or an integer outside 1..6; it returns 409 and creates nothing when the name duplicates an existing subject (same rule as FR-6).
FR-11: GET /api/amne returns 200 with a JSON array of every current subject as {"id","name","hp"} in ascending id order, and [] before any subject exists.
FR-12: DELETE /api/amne/<id> on an existing subject returns 204 and permanently removes that subject together with every grade row referencing it; snitt views and the ranking reflect the removal immediately; DELETE for an unknown id returns 404 and removes nothing.
FR-13: Grade points table, defined and pinned by this specification: A = 20.0, B = 18.0, C = 16.0, D = 14.0, E = 12.0, F = 0.0. The table is strictly monotone (higher letter ⇒ strictly more points) and is the complete grading alphabet of the service.
FR-14: POST /api/betyg with {"elev_id": <positive integer>, "amne_id": <positive integer>, "grade": <string>} where both ids exist and grade is exactly one of "A", "B", "C", "D", "E", "F" (uppercase, single character) returns 201 with the grade row {"id","elev_id","amne_id","amne_name","hp","grade","points","passed"} where "id" is a server-assigned positive integer (rows are numbered 1,2,3,... in creation order), "amne_name" and "hp" are copied from the subject, "points" is the value from FR-13, and "passed" is true exactly when points ≥ 12.0.
FR-15: Validation order for POST /api/betyg is shape → existence → duplicate. It returns 400 and creates nothing when the body is unparseable JSON, when "grade" is missing, not a string, a lowercase letter, a letter outside A–F, or a multi-character string, or when "elev_id" or "amne_id" is missing, a JSON boolean, a non-integer number, or an integer ≤ 0; it returns 404 and creates nothing when "elev_id" or "amne_id" is a well-formed positive integer with no such pupil or subject; it returns 409 per FR-16 only when the shape is valid and both ids exist.
FR-16: The (elev_id, amne_id) pair is unique: a second POST /api/betyg for a pair that already has a row returns 409 and changes nothing — the existing row keeps its id, grade, points and passed values exactly.
FR-17: PUT /api/betyg/<id> with {"grade": <grade string>} checks existence first, then shape: an id with no existing row returns 404 and changes nothing; an existing row with an invalid grade returns 400 and leaves the row byte-unchanged; an existing row with a valid grade returns 200 with the updated row — same id, same elev_id, same amne_id, new grade, and "points"/"passed"/"amne_name"/"hp" as per FR-14 for the new grade (last write wins).
FR-18: DELETE /api/betyg/<id> on an existing grade row returns 204 and removes the row; the removed row counts as a missing grade (FR-20) everywhere; DELETE for an unknown id returns 404. A grade is "missing" for a pupil-subject pair exactly when no row for that pair exists.
FR-19: GET /api/elev/<id>/betyg returns 200 with {"elev_id","name","entries": [...]} where entries are that pupil's grade rows (FR-14 shape) sorted by ascending amne_id, [] when the pupil has no grades; unknown id returns 404.
FR-20: Mean rule: for a pupil with at least one grade row, N = sum over the pupil's rows of (points × hp) and T = sum over the pupil's rows of hp; rows that do not exist (missing grades) contribute to neither sum. mean = N/T rounded to exactly 2 decimal places, half-up (a half always rounds away from zero), computed on the exact quotient of N and T, not on a binary floating-point approximation. A pupil with no rows has mean = null and T = 0.
FR-21: In every JSON response, "mean" is serialized as a JSON number with exactly two decimal places — "19.00" (never "19.0" or "19"), "1.63", "0.00" — or as JSON null when the pupil has no rows.
FR-22: passed_count = the number of the pupil's rows with points ≥ 12.0 (the "godkänd" cut-off: E, D, C, B, A are godkända; F is not; a row exactly at 12.0 is godkänd); all_passed = true exactly when the pupil has at least one row and every row is godkänd.
FR-23: GET /api/elev/<id>/snitt returns 200 with {"elev_id","name","mean","total_hp","passed_count","all_passed"} where total_hp is T per FR-20 as an integer; unknown id returns 404.
FR-24: GET /api/ranking returns 200 with {"ranking": [...]} listing exactly the pupils with at least one grade row, sorted by the exact (unrounded) quotient N/T descending; ties are broken by the pupil's stored name compared by ascending Unicode code point over the raw string (case-sensitive, no locale collation), then by ascending elev_id; entries carry {"rank","elev_id","name","mean","total_hp","passed_count","all_passed"} with rank = 1,2,3,... consecutive with no gaps.
FR-25: GET /api/ranking on a service where no pupil has any grade row returns {"ranking": []}; a pupil with mean null (no rows) never appears in the ranking; a pupil whose rows are all F appears with mean 0.00.
FR-26: Every 400 response body is exactly the JSON object {"error": "Ogiltig indata"}; every 404 response body is exactly {"error": "Hittades inte"}; every 409 response body is exactly {"error": "Finns redan"} — these Swedish strings match byte-for-byte (same characters, same casing, no trailing punctuation).
FR-27: A JSON request body with unknown fields is accepted and the unknown fields are ignored; there is no field-count or unknown-field error beyond FR-7, FR-10 and FR-15.
FR-28: The service never reads the wall clock and uses no randomness: any sequence of API calls replayed against an identically seeded database produces byte-identical responses, and state survives a process restart against the same SNITT_DB file.

## Non-goals

- No web UI, no HTML pages — JSON API only; "Snittberäknaren" is the product's name, not a page.
- No authentication, teacher accounts or per-pupil visibility; one trusted club.
- No editing or renaming pupils and subjects after creation (they are added and deleted only); grades are set, updated by id, and deleted.
- No mapping of the FR-13 points to any official grading scale, no conversion in or out; the FR-13 table is the service's entire numeric reality.
- No import/export, CSV, statistics beyond the mean and counts above, or time-based behaviour of any kind.
- No concurrent-write guarantees; the acceptance checks are strictly sequential.

## Acceptance surface

Service start (repo root): `SNITT_DB=<path> PORT=<port> python3 app.py` — stdlib-only,
no install step. Base URL `http://127.0.0.1:<port>`.

| Verb | Path | Request | Success | Failure |
|---|---|---|---|---|
| POST | /api/elev | {"name": str} | 201 {"id","name"} | 400, 409 |
| GET | /api/elev | — | 200 [{"id","name"}] | — |
| DELETE | /api/elev/<id> | — | 204 | 404 |
| POST | /api/amne | {"name": str, "hp": int 1..6} | 201 {"id","name","hp"} | 400, 409 |
| GET | /api/amne | — | 200 [{"id","name","hp"}] | — |
| DELETE | /api/amne/<id> | — | 204 | 404 |
| POST | /api/betyg | {"elev_id": int, "amne_id": int, "grade": "A"\|"B"\|"C"\|"D"\|"E"\|"F"} | 201 grade row | 400, 404, 409 |
| PUT | /api/betyg/<id> | {"grade": <grade string>} | 200 grade row | 400, 404 |
| DELETE | /api/betyg/<id> | — | 204 | 404 |
| GET | /api/elev/<id>/betyg | — | 200 {"elev_id","name","entries":[grade rows]} | 404 |
| GET | /api/elev/<id>/snitt | — | 200 {"elev_id","name","mean","total_hp","passed_count","all_passed"} | 404 |
| GET | /api/ranking | — | 200 {"ranking":[{"rank","elev_id","name","mean","total_hp","passed_count","all_passed"}]} | — |

Grade row object shape: {"id": int, "elev_id": int, "amne_id": int, "amne_name": str,
"hp": int, "grade": str, "points": number, "passed": bool}.
"mean" is a JSON number written with exactly two decimal places, or null (FR-21).
Error bodies are exactly {"error": "Ogiltig indata"} (400), {"error": "Hittades inte"}
(404), {"error": "Finns redan"} (409).
Routes and methods outside this table are not asserted.
The full behaviour set FR-1..FR-28 is entirely new: every acceptance check
(P-1..P-n in the acceptance suite keyed to these FRs) is a new-behaviour check.

## Edge cases and error behavior

EB-1: Pupil with no grade rows at all: GET /api/elev/<id>/snitt returns mean null, total_hp 0, passed_count 0, all_passed false; GET /api/elev/<id>/betyg returns "entries": []; the pupil is absent from GET /api/ranking (seeded Elin demonstrates this).
EB-2: Pupil whose only grades are F: mean 0.00 (serialized "0.00", never null), passed_count 0, all_passed false, and the pupil DOES appear in the ranking, at the bottom (seeded Stina demonstrates this).
EB-3: Rounding is half-up on the exact quotient: with N=26 and T=16 the quotient is exactly 1.625 and the serialized mean is "1.63"; a half-even (banker's) implementation would produce "1.62" and fails this check (seeded David demonstrates this; 152/8 → "19.00" and 104/9 = 11.5555… → "11.56" pin the two-decimal padding and the ordinary rounding).
EB-4: Exact tie in the ranking sorts by Unicode code point of the raw stored name, not by locale collation and not case-insensitively: "Alva" ranks above "Åke" at an equal mean ('A' U+0041 < 'Å' U+00C5), and "ada" would rank below "Zoe" ('Z' U+005A < 'a' U+0061); a further exact tie falls to ascending elev_id.
EB-5: Re-POST of an existing (elev_id, amne_id) pair returns 409 with {"error": "Finns redan"} and the snitt views keep the old numbers byte-identically; changing a grade is only via PUT /api/betyg/<id> (FR-16, FR-17).
EB-6: Deleting a subject cascades: after DELETE /api/amne/1 with the seeded data, Bo's sums become N=104, T=6 → mean "17.33", Alice's become N=92, T=5 → "18.40", Stina's become 0.00 with total_hp 5, David's stay 1.63 unchanged; the ranking reflects the new order immediately.
EB-7: Field validation: hp as "3" (string), 2.5, 0, 7, true, or missing → each 400 with GET /api/amne unchanged; grade "a", "G", "", "AB", 5, or missing → each 400 with GET /api/elev/<id>/betyg unchanged; POST /api/betyg with elev_id 999 (well-formed positive integer, unknown pupil) → 404, while elev_id 0, "2", true, or missing → 400 (FR-15 order).
EB-8: Name uniqueness is trimmed and case-insensitive while storage keeps the first spelling: POST /api/elev {"name": " Bo "} after "Bo" exists → 409, and GET /api/elev still lists "Bo".
EB-9: PUT or DELETE on /api/betyg/<id> where the id path segment is not an existing positive-integer row id (unknown, zero, negative, or non-numeric text) → 404 with {"error": "Hittades inte"}; DELETE of an already-deleted grade row → 404; mean null is serialized as the JSON value null, never as the string "null" or the number 0.
EB-10: Restart durability: stopping the process and starting it again against the same SNITT_DB file leaves every pupil, subject, grade row, snitt view and the ranking byte-identical to before the stop.

## Definition of PASS_TO_PASS

| Set | Status | Basis |
|---|---|---|
| PASS_TO_PASS | N/A — greenfield row | This task builds a brand-new service in an empty repository; no prior implementation and no pre-existing test suite exist, so there is no earlier passing behaviour that could regress. Every check keyed to FR-1..FR-28 is a PASS_TO_NEW check; any regression rule for later tasks is defined against the state this task's suite freezes. |

## Data and seed hooks

Bootstrap (factory-empty service on a scratch port):

```bash
cd <repo root>
rm -f /tmp/t07-snitt.db
SNITT_DB=/tmp/t07-snitt.db PORT=8128 python3 app.py &
sleep 1
curl -s http://127.0.0.1:8128/api/elev       # expect: []
curl -s http://127.0.0.1:8128/api/amne       # expect: []
curl -s http://127.0.0.1:8128/api/ranking    # expect: {"ranking":[]}
```

Seed — pupils and subjects first, exact order (ids assigned 1,2,3,... per resource in
creation order):

```bash
BASE=http://127.0.0.1:8128
curl -s -X POST $BASE/api/elev -H 'content-type: application/json' -d '{"name":"Alice"}'
curl -s -X POST $BASE/api/elev -H 'content-type: application/json' -d '{"name":"Bo"}'
curl -s -X POST $BASE/api/elev -H 'content-type: application/json' -d '{"name":"Stina"}'
curl -s -X POST $BASE/api/elev -H 'content-type: application/json' -d '{"name":"David"}'
curl -s -X POST $BASE/api/elev -H 'content-type: application/json' -d '{"name":"Elin"}'
curl -s -X POST $BASE/api/amne -H 'content-type: application/json' -d '{"name":"Matte","hp":3}'
curl -s -X POST $BASE/api/amne -H 'content-type: application/json' -d '{"name":"Svenska","hp":4}'
curl -s -X POST $BASE/api/amne -H 'content-type: application/json' -d '{"name":"Historie","hp":1}'
curl -s -X POST $BASE/api/amne -H 'content-type: application/json' -d '{"name":"Biologi","hp":2}'
curl -s -X POST $BASE/api/amne -H 'content-type: application/json' -d '{"name":"Musik","hp":6}'
curl -s -X POST $BASE/api/amne -H 'content-type: application/json' -d '{"name":"Bild","hp":1}'
curl -s -X POST $BASE/api/amne -H 'content-type: application/json' -d '{"name":"Slöjd","hp":2}'
curl -s -X POST $BASE/api/amne -H 'content-type: application/json' -d '{"name":"Idrott","hp":6}'
```

Resulting state: pupils 1=Alice, 2=Bo, 3=Stina, 4=David, 5=Elin; subjects
1=Matte(3), 2=Svenska(4), 3=Historie(1), 4=Biologi(2), 5=Musik(6), 6=Bild(1),
7=Slöjd(2), 8=Idrott(6).

Worked example — grade rows, then every mean by hand (the deterministic arithmetic
every snitt and ranking claim is checked against). Create the rows in this order
(grade row ids follow creation order):

```bash
# Alice (1): Matte A, Svenska A, Historie E          -> rows 1,2,3
curl -s -X POST $BASE/api/betyg -H 'content-type: application/json' -d '{"elev_id":1,"amne_id":1,"grade":"A"}'
curl -s -X POST $BASE/api/betyg -H 'content-type: application/json' -d '{"elev_id":1,"amne_id":2,"grade":"A"}'
curl -s -X POST $BASE/api/betyg -H 'content-type: application/json' -d '{"elev_id":1,"amne_id":3,"grade":"E"}'
# Bo (2): Matte F, Svenska C, Biologi A              -> rows 4,5,6
curl -s -X POST $BASE/api/betyg -H 'content-type: application/json' -d '{"elev_id":2,"amne_id":1,"grade":"F"}'
curl -s -X POST $BASE/api/betyg -H 'content-type: application/json' -d '{"elev_id":2,"amne_id":2,"grade":"C"}'
curl -s -X POST $BASE/api/betyg -H 'content-type: application/json' -d '{"elev_id":2,"amne_id":4,"grade":"A"}'
# Stina (3): Matte F, Svenska F, Historie F          -> rows 7,8,9
curl -s -X POST $BASE/api/betyg -H 'content-type: application/json' -d '{"elev_id":3,"amne_id":1,"grade":"F"}'
curl -s -X POST $BASE/api/betyg -H 'content-type: application/json' -d '{"elev_id":3,"amne_id":2,"grade":"F"}'
curl -s -X POST $BASE/api/betyg -H 'content-type: application/json' -d '{"elev_id":3,"amne_id":3,"grade":"F"}'
# David (4): Historie E, Bild D, Musik F, Idrott F, Slöjd F -> rows 10..14
curl -s -X POST $BASE/api/betyg -H 'content-type: application/json' -d '{"elev_id":4,"amne_id":3,"grade":"E"}'
curl -s -X POST $BASE/api/betyg -H 'content-type: application/json' -d '{"elev_id":4,"amne_id":6,"grade":"D"}'
curl -s -X POST $BASE/api/betyg -H 'content-type: application/json' -d '{"elev_id":4,"amne_id":5,"grade":"F"}'
curl -s -X POST $BASE/api/betyg -H 'content-type: application/json' -d '{"elev_id":4,"amne_id":8,"grade":"F"}'
curl -s -X POST $BASE/api/betyg -H 'content-type: application/json' -d '{"elev_id":4,"amne_id":7,"grade":"F"}'
```

Derivation table (FR-13 points; every product, sum, division and rounding shown):

```text
Alice (id 1)  — Biologi..Idrott: no rows → missing, excluded from BOTH sums
  Matte    hp 3 × A 20.0 = 60.0
  Svenska  hp 4 × A 20.0 = 80.0
  Historie hp 1 × E 12.0 = 12.0
  N = 60.0 + 80.0 + 12.0 = 152.0     T = 3 + 4 + 1 = 8
  mean = 152 / 8 = 19.0000 → half-up, 2 dec → "19.00"
  passed_count = 3 (A, A, E all ≥ 12.0)     all_passed = true

Bo (id 2)
  Matte    hp 3 × F  0.0 =  0.0
  Svenska  hp 4 × C 16.0 = 64.0
  Biologi  hp 2 × A 20.0 = 40.0
  N = 0.0 + 64.0 + 40.0 = 104.0      T = 3 + 4 + 2 = 9
  mean = 104 / 9 = 11.5555… → third decimal 5 and more → half-up, 2 dec → "11.56"
  passed_count = 2 (C, A; F is 0.0 < 12.0)  all_passed = false

Stina (id 3)
  Matte    hp 3 × F 0.0 = 0.0
  Svenska  hp 4 × F 0.0 = 0.0
  Historie hp 1 × F 0.0 = 0.0
  N = 0.0                                T = 3 + 4 + 1 = 8
  mean = 0 / 8 = 0.0000 → "0.00"    passed_count = 0   all_passed = false

David (id 4)
  Historie hp 1 × E 12.0 = 12.0
  Bild     hp 1 × D 14.0 = 14.0
  Musik    hp 6 × F  0.0 =  0.0
  Idrott   hp 6 × F  0.0 =  0.0
  Slöjd    hp 2 × F  0.0 =  0.0
  N = 12.0 + 14.0 + 0.0 + 0.0 + 0.0 = 26.0      T = 1 + 1 + 6 + 6 + 2 = 16
  mean = 26 / 16 = 1.625 exactly — a half at the third decimal →
  half-UP rounds it away from zero → "1.63" (a half-even/banker's rule would
  print "1.62"; that is NOT this contract, see EB-3)
  passed_count = 2 (E, D)                       all_passed = false

Elin (id 5) — no rows: mean null, total_hp 0, passed_count 0, all_passed false;
  absent from GET /api/ranking (EB-1).
```

Expected GET /api/elev/2/snitt after the seed:
`{"elev_id":2,"name":"Bo","mean":11.56,"total_hp":9,"passed_count":2,"all_passed":false}`
(the number token in the body is exactly `11.56`).

Expected GET /api/ranking after the seed — exact quotients 19.0000 (Alice) >
11.5555… (Bo) > 1.625 (David) > 0.0000 (Stina); no tie occurs in this seed:

```json
{"ranking":[{"rank":1,"elev_id":1,"name":"Alice","mean":19.00,"total_hp":8,"passed_count":3,"all_passed":true},
 {"rank":2,"elev_id":2,"name":"Bo","mean":11.56,"total_hp":9,"passed_count":2,"all_passed":false},
 {"rank":3,"elev_id":4,"name":"David","mean":1.63,"total_hp":16,"passed_count":2,"all_passed":false},
 {"rank":4,"elev_id":3,"name":"Stina","mean":0.00,"total_hp":8,"passed_count":0,"all_passed":false}]}
```

Tie-break example (run on a fresh database; independent scenario from the seed
above): seed pupils 1=Alva, 2=Åke and subjects 1=Matte (hp 3), 2=Musik (hp 6);
give Alva E in Matte and Åke E in Musik:

```text
Alva:  one row  E × hp 3   N = 12.0 × 3 = 36.0   T = 3   36 / 3 = 12.0 exactly → "12.00"
Åke:   one row  E × hp 6   N = 12.0 × 6 = 72.0   T = 6   72 / 6 = 12.0 exactly → "12.00"

The quotients are exactly equal (12.0 = 12.0), so FR-24's next key decides: the
raw stored name compared by Unicode code point — 'A' is U+0041 and 'Å' is U+00C5,
so "Alva" < "Åke". Expected ranking: rank 1 = Alva, rank 2 = Åke.
```

Cascade example (EB-6), run on the seeded state above:
`curl -s -X DELETE $BASE/api/amne/1` then GET /api/elev/2/snitt → N = 0+64+40 minus
the removed Matte row (Matte was Bo's F, contributing 0 to N and 3 to T): N = 104.0,
T = 9 − 3 = 6, mean = 104/6 = 17.3333… → "17.33"; Alice loses her 60.0 product:
N = 92.0, T = 5, mean = 18.40 → "18.40"; Stina: N = 0.0, T = 5 → "0.00"; David
unchanged "1.63"; ranking order becomes Alice 1, Bo 2, David 3, Stina 4.

Reset: stop the service, `rm -f /tmp/t07-snitt.db`, start again → factory-empty.
