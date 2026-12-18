# T08 — Lagerfifo: FIFO inventory with COGS costing, batch ledger and CSV goods-in import

Greenfield task. The implementer builds this service from scratch: stdlib-only Python
HTTP (no third-party packages) with a SQLite file for persistence. The service reads the
`PORT` environment variable (default 8000) and the database path from `LAGERFIFO_DB`
(default `lagerfifo.db`). All behaviour below is deterministic and machine-assertable —
no wall-clock reads, no randomness, no human judgment, and no floating-point money.
The service speaks Swedish to its users (product voice: "Lagerfifo"); the contract below
is what gets built.

## User story

I run a small bakery "Bulle & Bit" and I keep my stock in the back room as delivery
batches: every delivery of flour or cinnamon comes at its own price on its own day.
When I ship goods out I want the OLD batches to leave first — first in, first out — even
when one shipment has to be filled from two or three batches, and I want the true cost of
each shipment (COGS) down to the öre, never an average that hides what I really paid.
Receiving should be honest bookwork: I type small deliveries into the API and drag the
bank's weekly delivery list in as a CSV. If the back room does not hold enough pieces for
a shipment, the shipment must fail completely and loudly — a bakery never ships a half
order and silently eats the difference. Every article carries a low-stock alarm level and
one endpoint shows me what I need to reorder today. The whole point: given the same
batches and shipments in, the same remaining stock and the same COGS come out, every
time, to the öre.

## Functional requirements

FR-1: Running `python3 app.py` from the repo root starts the service on the TCP port named in env var `PORT` (default 8000 when unset); the port answers an HTTP request on the IPv4 loopback address 127.0.0.1 within 5 seconds of launch (a wildcard or dual-stack bind satisfies this). Stdlib only, no install step.
FR-2: State persists in a SQLite file whose path comes from the `LAGERFIFO_DB` environment variable (default `lagerfifo.db`); a fresh path yields a factory-empty service, and all state survives a stop/restart against the same file.
FR-3: Every non-empty response has `Content-Type: application/json`; a successful DELETE is 204 with no body.
FR-4: The service never reads the wall clock and uses no randomness: any sequence of API calls replayed against an identically seeded database produces byte-identical responses.
FR-5: POST /api/articles with {"namn": <string, non-empty after trimming surrounding whitespace>, "lowlarm_antal": <JSON integer ≥ 0, booleans rejected>} creates an article and returns 201 with {"id", "namn", "lowlarm_antal"}; ids are assigned 1,2,3... per resource type in creation order.
FR-6: GET /api/articles returns 200 with a JSON array of every current article as {"id","namn","lowlarm_antal"} in ascending id order, and [] before any article exists.
FR-7: GET /api/articles/<id> returns 200 with the article object, and 404 with a JSON error object when no article with that id exists.
FR-8: POST /api/articles with a `namn` equal to an existing article name under the NAME-EQUIVALENCE rule (trim surrounding whitespace, then Unicode casefold; the first spelling recorded is the stored one) returns 409 and creates nothing.
FR-9: POST /api/articles with a missing, empty, whitespace-only or non-string `namn`, or with a missing, non-integer (including JSON true/false), or negative `lowlarm_antal`, returns 400 and creates nothing.
FR-10: DELETE /api/articles/<id> returns 204 when the article's total remaining stock is exactly 0; the article and all of its batch rows are removed; afterwards GET /api/articles/<id> and GET /api/articles/<id>/lager return 404 for that id. Stored shipment rows are never rewritten (FR-21).
FR-11: DELETE /api/articles/<id> returns 409 when the article has any remaining stock (> 0), and removes nothing.
FR-12: DELETE /api/articles/<id> returns 404 when no article with that id exists (including a non-integer or ≤ 0 id in the path).
FR-13: POST /api/batches with {"article_id": <int>, "antal": <JSON integer ≥ 1>, "enhetspris_kr": <money string, FR-15>, "datum": <date string, FR-16>} creates an inbound batch and returns 201 with {"id", "article_id", "antal", "enhetspris_kr", "datum"}; `antal` is the inbound quantity as given.
FR-14: POST /api/batches with a missing, non-integer (including JSON true/false) or < 1 `antal` returns 400 and creates nothing (zero-qty inbound is an error, not a no-op batch).
FR-15: `enhetspris_kr` must be a JSON **string** matching `^[0-9]+\.[0-9]{2}$` — a non-negative decimal with exactly two decimals and a dot separator ("0.00" is legal). Anything else — missing, a JSON number (e.g. `4.0`), a comma decimal ("4,00"), one or three decimals, a leading sign, an empty string — returns 400 and creates nothing. All money arithmetic is integer öre (1 kr = 100 öre); IEEE floating point is never used for money (FR-21).
FR-16: `datum` must match `^\d{4}-\d{2}-\d{2}$` and name a real Gregorian calendar date ("2026-02-30" and "2026-02-99" are not dates). A future date is legal (the service never reads the clock). Any other shape returns 400 and creates nothing.
FR-17: POST /api/batches with a body that is otherwise valid but names a nonexistent `article_id` returns 404 with a JSON error object and creates nothing. Field errors (400) take precedence over the unknown-article error (404) whenever both apply.
FR-18: GET /api/articles/<id>/lager returns 200 with a JSON array of that article's batches that have remaining quantity > 0, each as {"batch_id", "datum", "antal", "enhetspris_kr"} where `antal` is the REMAINING quantity, sorted by datum ascending then batch_id ascending; [] for an existing article with no remaining stock; 404 for a nonexistent article.
FR-19: POST /api/shipments with {"article_id": <int>, "antal": <JSON integer ≥ 1>} that can be filled (FR-22) returns 201 with a SHIPMENT OBJECT: {"id", "article_id", "namn", "antal", "cogs_kr", "lines": [{"batch_id", "datum", "antal", "enhetspris_kr", "kostnad_kr"}...]}; `namn` is the article name at shipment time; `lines` are in consumption order with each line's `antal` = the quantity consumed from that batch and `kostnad_kr` that line's cost; `cogs_kr` is the total cost of the shipment.
FR-20: FIFO consumption — batches are consumed strictly in order of the ORDER KEY (datum ascending, then batch_id ascending): earlier batch date first; batches sharing one datum are consumed in ascending batch id (insertion order). A shipment may split across several batches; a batch's remaining quantity never goes below 0; a batch at remaining 0 is never consumed again and never appears in FR-18 output.
FR-21: Money rule, pinned exact — all arithmetic happens in integer öre. For each line: kostnad (öre) = consumed `antal` × batch unit price in öre; cogs (öre) = Σ line kostnad. `kostnad_kr` and `cogs_kr` are rendered as strings with exactly two decimals from those integers ("186.25"). A shipment row is an immutable snapshot: batch rows it consumed may later vanish (FR-10 cascade) without rewriting any stored or re-served shipment row.
FR-22: Shortage — if the requested `antal` exceeds the article's total remaining stock at request time, the response is 409 with body exactly {"error": "Otillräckligt lager"} and ZERO side effects: no batch quantity is consumed, no shipment row is created, and the FR-18 and FR-25 endpoints read exactly as before the attempt (the shipment is atomic all-or-nothing; a partially consumed state is a contract violation).
FR-23: POST /api/shipments with a missing, non-integer (including JSON true/false) or < 1 `antal` returns 400 and creates nothing; with an otherwise-valid body naming a nonexistent `article_id` it returns 404 and creates nothing; 400 takes precedence over 404 when both apply.
FR-24: GET /api/shipments returns 200 with a JSON array of every shipment object in ascending id order, and [] before any shipment exists.
FR-25: GET /api/larm returns 200 with a JSON array of {"article_id", "namn", "i_lager", "lowlarm_antal"} for exactly those articles whose total remaining stock `i_lager` is STRICTLY BELOW their `lowlarm_antal` (i_lager == lowlarm_antal is NOT an alarm; `lowlarm_antal` 0 can never alarm; i_lager 0 with threshold ≥ 1 alarms), sorted by article_id ascending; [] when no article qualifies.
FR-26: POST /api/import/batches.csv accepts a `multipart/form-data` request whose part named exactly `file` carries the CSV, decoded as UTF-8. The first line, after trimming surrounding whitespace (including CR), must be exactly `artikel,datum,antal,enhetspris_kr`. A wrong or missing header, a request that is not multipart/form-data, a missing `file` part, or content that is not valid UTF-8 returns 400 and imports nothing.
FR-27: Each valid CSV data row (processed in file order) creates an inbound batch exactly as FR-13 would — same quantity, money and date validation — with `artikel` resolved to a stored article by the NAME-EQUIVALENCE rule of FR-8. The response is 200 {"imported": <count of created batches>, "skipped": [{"rad": <integer>, "orsak": <string>}]}; `rad` is the 1-based PHYSICAL LINE number of the file (the header is line 1, the first data row is line 2). A header-only file returns 200 {"imported": 0, "skipped": []}.
FR-28: A bad CSV data row is skipped with its reason while the rest of the file still imports. Per row: trim every comma-separated field (including CR); if the row does not split into exactly 4 fields the reason is "felaktig rad"; otherwise checks run in the fixed order artikel → datum → antal → pris and the first failure decides the reason, verbatim: "okänd artikel" (no article matches), "felaktigt datum" (FR-16), "felaktigt antal" (not `^[0-9]+$` or < 1), "felaktigt pris" (FR-15 pattern). A line that is empty after trimming is ignored entirely — it counts as neither imported nor skipped (a trailing newline at end of file is safe).
FR-29: Duplicate CSV rows — identical or not — each create their own batch (both count); nothing is deduplicated, and the NAME-EQUIVALENCE rule never applies across rows.

## Non-goals

- No web UI, no HTML pages — JSON API only.
- No authentication, sessions or per-user views; one trusted bakery.
- No wall-clock behaviour: no "today", no expiry, no reports by current date — every date is caller-supplied.
- No editing of any stored object (articles, batches, shipments are an append-only ledger); the only delete is the FR-10/FR-11 zero-stock article delete.
- No global batch list endpoint — per-article FR-18 is the batch surface; no article search.
- No CSV export, no CSV quoting/escaping, no alternative delimiters or encodings — one plain comma format.
- No concurrent-write guarantees; the acceptance checks are strictly sequential.

## Acceptance surface

Service start (repo root): `LAGERFIFO_DB=<path> PORT=<port> python3 app.py` — stdlib-only,
no install step. Base URL `http://127.0.0.1:<port>`.

| Verb | Path | Request | Success | Failure |
|---|---|---|---|---|
| POST | /api/articles | {"namn","lowlarm_antal"} | 201 {"id","namn","lowlarm_antal"} | 400, 409 |
| GET | /api/articles | — | 200 [{"id","namn","lowlarm_antal"}] | — |
| GET | /api/articles/<id> | — | 200 article object | 404 |
| DELETE | /api/articles/<id> | — | 204 | 404, 409 |
| POST | /api/batches | {"article_id","antal","enhetspris_kr","datum"} | 201 batch object | 400, 404 |
| GET | /api/articles/<id>/lager | — | 200 [{"batch_id","datum","antal","enhetspris_kr"}] | 404 |
| POST | /api/shipments | {"article_id","antal"} | 201 shipment object | 400, 404, 409 |
| GET | /api/shipments | — | 200 [shipment objects] | — |
| GET | /api/larm | — | 200 [{"article_id","namn","i_lager","lowlarm_antal"}] | — |
| POST | /api/import/batches.csv | multipart/form-data, file part named `file` | 200 {"imported","skipped"} | 400 |

Shipment object: {"id","article_id","namn","antal","cogs_kr","lines":[{"batch_id","datum","antal","enhetspris_kr","kostnad_kr"}]}.
Every 4xx response carries a JSON object with an `error` key; the TEXT is asserted only for the
FR-22 shortage reply ("Otillräckligt lager") — elsewhere only the status code is asserted.
Money fields (`enhetspris_kr`, `kostnad_kr`, `cogs_kr`) are strings matching `^[0-9]+\.[0-9]{2}$`.
The full behaviour set FR-1..FR-29 is entirely new: every acceptance check is a new-behaviour check.

## Edge cases and error behavior

EB-1: Same-datum tie — two batches share one `datum`; consumption follows ascending batch_id among them, and FR-18 lists them likewise (worked-example S1 consumes batch 1 before batch 2, both 2026-01-05) (FR-20).
EB-2: Shortage atomicity — after any 409 shortage, GET /api/articles/<id>/lager, GET /api/shipments and GET /api/larm read exactly as before the attempt: zero side effects (FR-22; worked-example S4).
EB-3: Alarm boundary — i_lager equal to `lowlarm_antal` is NOT an alarm; one piece fewer IS; `lowlarm_antal` 0 never alarms; zero stock with threshold ≥ 1 alarms (FR-25).
EB-4: Zero-qty writes — inbound `antal` 0 or negative → 400 (FR-14); shipment `antal` 0 or negative → 400 (FR-23); there is no such thing as a no-op batch or no-op shipment.
EB-5: Money format — "4.0", "4.000", "4,00", "-1.00", the JSON number 4.0, and "" each return 400 from POST /api/batches and create nothing; "0.00" is legal (FR-15).
EB-6: Date validity — "2026-02-30", "2026-02-99", "2026-1-05", "05-01-2026" each return 400; the future date "2031-01-04" returns 201 (FR-16).
EB-7: CSV whole-file errors — wrong header, missing header (empty file), missing `file` part, or non-UTF-8 bytes each return 400 with zero imports; header-only file returns 200 {"imported":0,"skipped":[]} (FR-26).
EB-8: CSV per-row errors — unknown article, invalid date, qty 0, invalid price each appear in `skipped` with their pinned `orsak` and pinned `rad` while the valid rows still import (FR-27, FR-28; worked-example import step).
EB-9: CSV name matching — "kanelbulle" and " Kanelbulle " both resolve to the stored article "Kanelbulle"; two identical rows both import as separate batches (FR-8 rule, FR-27, FR-29).
EB-10: Article delete — with remaining stock → 409 and nothing removed (worked-example S6); at exactly 0 remaining → 204 and the article's batches disappear (later GET on it and its lager → 404), while GET /api/shipments rows naming that article stay byte-identical, copied `namn` included (FR-10, FR-11).

## Definition of PASS_TO_PASS

| Set | Status | Basis |
|---|---|---|
| PASS_TO_PASS | N/A — greenfield row | This task builds a brand-new service in an empty repository; no prior implementation and no pre-existing test suite exist, so there is no earlier passing behaviour that could regress. Every check keyed to FR-1..FR-29 is a PASS_TO_NEW check; any regression rule for later tasks is defined against the state this task's suite freezes. |

## Data and seed hooks

Bootstrap (factory-empty service on a scratch port):

```bash
cd <repo root>
rm -f /tmp/t08-lager.db
LAGERFIFO_DB=/tmp/t08-lager.db PORT=8181 python3 app.py &
sleep 1
curl -s http://127.0.0.1:8181/api/articles     # expect: []
curl -s http://127.0.0.1:8181/api/shipments    # expect: []
curl -s http://127.0.0.1:8181/api/larm         # expect: []
```

Seed (exact order; ids are assigned 1,2,3... per resource in creation order):

```bash
BASE=http://127.0.0.1:8181
curl -s -X POST $BASE/api/articles -H 'content-type: application/json' -d '{"namn":"Kanelbulle","lowlarm_antal":30}'
curl -s -X POST $BASE/api/articles -H 'content-type: application/json' -d '{"namn":"Kardemummabulle","lowlarm_antal":10}'
curl -s -X POST $BASE/api/batches  -H 'content-type: application/json' -d '{"article_id":1,"antal":100,"enhetspris_kr":"3.50","datum":"2026-01-05"}'
curl -s -X POST $BASE/api/batches  -H 'content-type: application/json' -d '{"article_id":1,"antal":50,"enhetspris_kr":"4.00","datum":"2026-01-05"}'
curl -s -X POST $BASE/api/batches  -H 'content-type: application/json' -d '{"article_id":1,"antal":40,"enhetspris_kr":"4.25","datum":"2026-01-12"}'
printf 'artikel,datum,antal,enhetspris_kr\nKardemummabulle,2026-02-01,25,6.00\nkanelbulle,2026-01-20,10,3.75\nKardemummabulle,2026-02-03,25,6.00\nStockholmsmuggla,2026-02-05,10,7.00\nKardemummabulle,2026-02-99,10,6.00\nKardemummabulle,2026-02-10,0,5.00\n' > /tmp/t08-import.csv
curl -s -X POST $BASE/api/import/batches.csv -F file=@/tmp/t08-import.csv
```

State after the seed: articles 1=Kanelbulle (lowlarm 30), 2=Kardemummabulle (lowlarm 10);
batches 1–3 as posted; the import creates batches 4 (25 @ 6.00 @ 2026-02-01, article 2),
5 (10 @ 3.75 @ 2026-01-20, article 1 via "kanelbulle") and 6 (25 @ 6.00 @ 2026-02-03,
article 2 — a duplicate-style row that counts, FR-29) and responds exactly

```json
{"imported": 3, "skipped": [{"rad": 5, "orsak": "okänd artikel"},
                            {"rad": 6, "orsak": "felaktigt datum"},
                            {"rad": 7, "orsak": "felaktigt antal"}]}
```

Worked example (the deterministic öre arithmetic every money and FIFO claim is checked
against; hand-verified line by line, 1 kr = 100 öre, all sums are integer öre):

Kanelbulle FIFO order at start: batch 1 (2026-01-05, id 1), batch 2 (2026-01-05, id 2),
batch 3 (2026-01-12, id 3), batch 5 (2026-01-20, id 5) — note batch 5 was imported later by
id yet sorts after batch 3 by its later datum: the order key is (datum, batch_id), FR-20.

| Step | Shipment | Consumed line: batch × qty × unit (öre) | Line cost (öre) | cogs (öre → string) | Remaining batches after (qty @ öre) |
|---|---|---|---|---|---|
| S1 | art 1, antal 130 | b1: 100 × 350 | 35000 | 47000 → "470.00" | b2: 20 @ 400, b3: 40 @ 425, b5: 10 @ 375 (total 70) |
|    |  | b2: 30 × 400 | 12000 |  | b1: 0 (leaves FR-18 list) |
| S2 | art 1, antal 45 | b2: 20 × 400 | 8000 | 18625 → "186.25" | b3: 15 @ 425, b5: 10 @ 375 (total 25) |
|    |  | b3: 25 × 425 | 10625 |  | b2: 0 (leaves FR-18 list) |
| S3 | art 2, antal 30 | b4: 25 × 600 | 15000 | 18000 → "180.00" | b6: 20 @ 600 (total 20) |
|    |  | b6: 5 × 600 | 3000 |  | b4: 0 (leaves FR-18 list) |
| S4 | art 1, antal 30 | total remaining 25 < 30 → 409 {"error":"Otillräckligt lager"} | — | zero side effects | b3: 15 @ 425, b5: 10 @ 375 (total 25, unchanged) |

S1 response check: `lines` in consumption order
[{"batch_id":1,"datum":"2026-01-05","antal":100,"enhetspris_kr":"3.50","kostnad_kr":"350.00"},
 {"batch_id":2,"datum":"2026-01-05","antal":30,"enhetspris_kr":"4.00","kostnad_kr":"120.00"}],
"cogs_kr":"470.00", "namn":"Kanelbulle" — the split-across-two-same-datum-batches case (EB-1).
S2 is the split across different dates; 25 × 425 = 10625 öre = "106.25", 20 × 400 = 8000 öre =
"80.00", 18625 öre = "186.25". S4 is the shortage-rollback case: afterwards GET /api/shipments
still lists exactly 3 shipments, and both lager reads and the alarm read are unchanged.

| Step | Read | Expected |
|---|---|---|
| S5 | GET /api/larm | [{"article_id":1,"namn":"Kanelbulle","i_lager":25,"lowlarm_antal":30}] — 25 < 30 alarms; art 2 at 20 < 10 is false → absent (EB-3) |
| S6 | DELETE /api/articles/1 | 409 and the article stays — 25 pieces remain (FR-11, EB-10) |
| S7 | GET /api/articles/1/lager | [{"batch_id":3,"datum":"2026-01-12","antal":15,"enhetspris_kr":"4.25"},{"batch_id":5,"datum":"2026-01-20","antal":10,"enhetspris_kr":"3.75"}] |
| S8 | GET /api/articles/2/lager | [{"batch_id":6,"datum":"2026-02-03","antal":20,"enhetspris_kr":"6.00"}] |

Reset: stop the service, `rm -f /tmp/t08-lager.db`, start again → factory-empty (FR-2).
Environment: must run on a fresh checkout with only Python 3.10+ installed — no third-party
packages, no network access beyond loopback.
