# Task T15 — Kassan (retail day-register: receipts, refunds, dagsslut reconciliation, cash drawer)

Greenfield task. The implementer builds this service from scratch: ONE file `app.py` at the
sandbox root, Python 3 standard library only (`http.server` + `sqlite3` idiom — no third-party
packages, no install step; see Q9). The service reads env `PORT` (default 8000) and env
`KASSAN_DB` (default `kassan.db` resolved against the working directory). All behaviour below is
deterministic and machine-assertable — the service never reads a wall clock, uses no randomness,
and normalizes no Unicode: every value a test can observe is pinned here or is an implementation
detail a test must not assert on. Swedish strings are user-facing copy quoted byte-exact (UTF-8,
NFC — see FR-5 and Q7); everything else is English. Length note: a task spec enumerates its whole
acceptance contract, so it exceeds the 150-line report norm. This document is SELF-CONTAINED.

## §Context — harness environment (boot contract)

The bench runner starts the sealed acceptance suite with exactly three environment variables:
`WFAB_APP_DIR` (the sandbox root — the directory containing `app.py`), `WFAB_PORT` (a free
loopback TCP port), and `WFAB_DB` (a scratch SQLite file path). The sealed conftest spawns, per
test, `python3 app.py` with `cwd = WFAB_APP_DIR` and an env carrying the app-facing pair
`PORT = WFAB_PORT` and `KASSAN_DB = WFAB_DB` (the runner injects all three WFAB_* to these same
values; the app itself reads ONLY `PORT` and `KASSAN_DB`, never the WFAB_* trio). Readiness is
polled on `GET /api/kvitton` until HTTP 200 within 6 s of launch (enforcing FR-1's 5 s clause
with 1 s of poll slack — a service not answerable inside the window fails, it is not tolerated).
Between tests the harness deletes the SQLite file (and WAL sidecars) and respawns — the factory-
empty posture of FR-2. Traffic is `http://127.0.0.1:<port>` only; execution is strictly
sequential (one server bound to one WFAB_PORT at a time). Nothing else about the harness is the
builder's concern.

## User story

We run a small shop and our day register ("kassan") must finally be digital. Today every
receipt is a guess and every evening the drawer is reconciled by shrugging. As the shopkeeper I
register each sale (försäljning) and each refund (retur) with its payment type — card (kort),
Swish (swish) or cash (kontant) — and get a numbered receipt (kvitto ns nummer är dess id). A
refund may never exceed the day's takings for that payment type, so the drawer can never go
short. Every evening `GET /api/dagsslut?datum=...` gives the day's reconciliation report, and
`GET /api/kassan` tells me how much cash is in the drawer right now. The register is an
append-only ledger: mistakes are corrected by a refund, never by deleting a receipt. The service
speaks Swedish to the operator; the API contract below is what gets built.

## Functional requirements

### Ledger model

FR-1: Running `python3 app.py` from the sandbox root starts the service listening on the TCP
port named in env `PORT` (default 8000 when `PORT` is unset), bound so that
`http://127.0.0.1:<port>` answers an HTTP request within 5 seconds of launch. Implementation is
the Python 3 standard library only — no third-party packages, no install step.

FR-2: Persistence is a SQLite file whose path comes from env `KASSAN_DB` (default `kassan.db`
resolved against the working directory); a fresh (non-existent) file yields a factory-empty
service, and deleting that file (and any WAL sidecars) while the service is stopped yields a
factory-empty service on next start.

FR-3: Every response with a body has `Content-Type: application/json` (a `; charset=utf-8`
parameter is allowed). Every 4xx body is a JSON object with exactly one key `"error"` holding a
non-empty string. Any request whose method+path matches no defined route answers 404 with such a
body (this includes `GET /api/kvitton/` with a trailing slash, `POST /api/seed/reset` reached via
GET, and any verb other than the ones in the endpoint table). Successful responses are never
empty-bodied (there is no DELETE route).

FR-4: Money is an integer number of ÖRE on the wire everywhere — request fields, response fields,
SQLite storage — as JSON integers. There is no float money, no `kr` display string, no rounding
anywhere: every sum in this spec is exact integer arithmetic. A monetary amount must be ≥ 1 öre
(a 0-öre transaction does not exist; corrections are refunds, FR-12).

FR-5: Wire words (byte-exact, case-sensitive, NO Unicode normalization or casefolding anywhere
— see Q7): `typ` ∈ {`försäljning`, `retur`}; `betalning` ∈ {`kort`, `swish`, `kontant`}. The
composed (NFC) forms are the ONLY accepted forms: an NFD request word (`o` + combining diaeresis
U+0308 instead of U+00F6) is not a word and is 400; capitalized variants (`Retur`, `Sälj`) are
400. Response rows echo the accepted words byte-exact NFC.

FR-6: Every `ts` (transaction timestamp) must match exactly
`^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$` AND name a real Gregorian calendar moment (year 0000 is
not a year; `2026-02-30` is not a day; `2026-02-29` is not a day in 2026 but is in 2028; `24:00`
is not an hour). Naive wall-clock values — no timezone suffix, no UTC offset, no fractional
seconds; anything else is a 400. The service never reads a clock: all time arrives in requests.

FR-7: A transaction row (a "kvitto") is exactly the JSON object
`{"id": int, "typ": "försäljning"|"retur", "belopp_ore": int, "betalning": "kort"|"swish"|"kontant", "ts": str}`
— this exact key set, no extra keys, in any object member order. The receipt number IS `id`:
there is no separate numbering.

FR-8: GET /api/kvitton returns 200 with a JSON array of ALL recorded rows in ascending `id`
order, and `[]` when nothing is recorded. GET never mutates state.

FR-9: POST /api/kvitton with body `{"typ", "belopp_ore", "betalning", "ts"}` that passes the
FR-10 checks returns 201 with the created row (FR-7 keys; `id` assigned per FR-14). Extra body
keys are ignored. A missing required key is handled by the FR-10 check that owns that field
(missing == invalid).

FR-10: POST /api/kvitton validation order — checks run in exactly this order, the FIRST failing
check produces the response, nothing is recorded on any 4xx. Bodies failing several checks have
exactly one deterministic response; the pinned error values are byte-exact (all Swedish chars in
NFC: å/ä/ö are single code points U+00E5/U+00E4/U+00F6, never decomposed):

| # | condition (first match wins) | status | pinned `"error"` value |
|---|---|---|---|
| 0 | body is not parseable JSON, or parses to a non-object (array/scalar/empty) | 400 | `kroppen måste vara ett JSON-objekt` |
| 1 | `typ` missing or not one of the two FR-5 words | 400 | `typ måste vara försäljning eller retur` |
| 2 | `belopp_ore` missing; or not a JSON integer (`true`/`false` do NOT count as integers, and float form `100.0` is NOT an integer); or < 1 | 400 | `belopp_ore måste vara ett positivt heltal i öre` |
| 3 | `betalning` missing or not one of the three FR-5 words | 400 | `betalning måste vara kort, swish eller kontant` |
| 4 | `ts` missing or FR-6-invalid | 400 | `ts måste vara ett giltigt datum och tid på formatet YYYY-MM-DDTHH:MM:SS` |
| 5 | `ts` is not strictly later than the `ts` of every already-recorded transaction (empty ledger: vacuously true) | 409 | `ts måste vara senare än registrerat kvitto` |
| 6 | `typ` == `retur` AND `belopp_ore` exceeds the day net (FR-12 formula) for its `betalning` on date(`ts`) | 409 | `retur överstiger dagens försäljning för <betalning>` — `<betalning>` the request's payment word verbatim |

Check 6's pinned example (betalning `kontant`): `retur överstiger dagens försäljning för kontant`
— NFC bytes: the three `ö` are U+00F6 = 0xC3 0xB6 and the one `ä` in `försäljning` is U+00E4 =
0xC3 0xA4; a response carrying decomposed (NFD) sequences is a contract violation (Q7).

FR-11: Day attribution — the day of a transaction is the calendar date component of its `ts`.
Formally day D owns the half-open interval `[D 00:00:00, (D+1) 00:00:00)`: a transaction at
exactly `2026-03-10T00:00:00` belongs to 2026-03-10 (midnight belongs to the NEW day) and one at
`2026-03-09T23:59:59` belongs to 2026-03-09. For the pinned fixed-width FR-6 format this is
identical to the string-prefix rule `ts[:10] == D`, and for the pinned fixed-width date format
lexicographic order equals chronological order.

FR-12: The refund rule (running net, pinned). Define, for date D and payment type B, over the
transactions RECORDED at the moment of validation:
`net(D, B) = Σ belopp_ore of recorded försäljning rows with date(ts)=D and betalning=B − Σ belopp_ore of recorded retur rows with the same D and B`.
A `retur` with belopp b and `ts` on day D is REFUSED (409, FR-10 check 6) iff `b > net(D, B)`;
`b == net(D, B)` is legal (the net may reach exactly 0). Consequences pinned: `net(D, B)` is
never negative in any report; a refused refund records nothing (the ledger and every report are
unchanged); `försäljning` rows have no such ceiling.

FR-13: Timestamp monotonicity — the ledger is one strictly-increasing append-only log: every
recorded `ts` is strictly later than the previously recorded `ts` (globally, not per type). A
`ts` equal to or earlier than the current maximum answers 409 (FR-10 check 5). Consequently two
transactions can never share a `ts`, and id order == recording order == `ts` order — no
tie-break is ever needed anywhere in this service.

FR-14: Receipt ids are positive integers assigned 1, 2, 3, … in recording order. Pinned rules:
(a) at all times the id set is exactly `{1..N}` where N is the row count — no gaps, because a
refused POST consumes NO id and no delete exists; (b) no id is ever reissued while rows exist —
after a restart the next id is `max(existing id) + 1`; (c) after `POST /api/seed/reset` (FR-19),
or against a fresh file, the ledger is empty and the next id is 1 again — the reset state is API-
indistinguishable from a never-used fresh database (Q6); (d) the next id depends only on the row
set, never on a dead counter: an implementation whose next id survives a DB-file wipe is wrong.

FR-15: GET /api/kvitton/<id> returns 200 with the row (FR-7) when `<id>` matches `^[1-9][0-9]*$`
AND names a recorded row; otherwise 404 (unknown id, `0`, `007`, `-3`, `abc`, `1.5` are all 404 —
the segment is matched literally, never normalized). 404 body per FR-3 (string not further
pinned).

### Reports

FR-16: GET /api/dagsslut?datum=<YYYY-MM-DD> — `datum` is REQUIRED and must match
`^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$` AND name a real calendar day (2026-02-30 fails;
2028-02-29 passes). Missing or invalid → 400 with the pinned value
`datum måste vara ett giltigt datum på formatet YYYY-MM-DD` (one message for malformed AND
unreal). Extra query parameters are ignored.

FR-17: A valid dagsslut request returns 200 with exactly:

```json
{"datum": "<echoed datum>",
 "antal":   {"salu": <int>, "retur": <int>},
 "salu":    {"kort": <int>, "swish": <int>, "kontant": <int>},
 "retur":   {"kort": <int>, "swish": <int>, "kontant": <int>},
 "netto":   {"kort": <int>, "swish": <int>, "kontant": <int>},
 "summa_salu": <int>, "summa_retur": <int>, "summa_netto": <int>,
 "kassa_rorelse": <int>}
```

where, over rows with date(ts) = datum: `antal.salu`/`antal.retur` are row counts by typ;
`salu.B`/`retur.B` are Σ belopp_ore by typ and betalning B; `netto.B = salu.B − retur.B`
(≥ 0 by FR-12); `summa_salu = Σ salu.B`, `summa_retur = Σ retur.B`, `summa_netto = summa_salu −
summa_retur`; `kassa_rorelse = netto.kontant` (the day's cash-drawer movement). A day with no
rows returns all zeros with the echoed `datum` — 200, not 404 (state, not error; same for any
future or far-past valid date). All values are JSON integers; zero is `0`, never `"0"`.

FR-18: GET /api/kassan returns 200 with exactly
`{"saldo_ore": <int>, "antal_salu": <int>, "antal_retur": <int>}` where `saldo_ore = Σ kontant
försäljning − Σ kontant retur` over ALL recorded rows (the cash-drawer balance; there is no
opening float — the drawer starts empty, Q4), `antal_salu`/`antal_retur` are all-time row counts
by typ. By FR-12 `saldo_ore` can never be negative — it is observable and pinned (a negative
balance is an implementation bug). On a factory-empty service: `{"saldo_ore": 0, "antal_salu": 0,
"antal_retur": 0}`.

FR-19: POST /api/seed/reset returns 200 with the exact JSON object `{"ok": true}` (parsed body
equals `{"ok": true}`; key set exactly `{"ok"}`). It deletes every transaction row AND resets
the id counter, so afterwards: `GET /api/kvitton` → `[]`, `GET /api/kassan` → all-zero FR-18
body, any dagsslut → zeros, the next successful POST has `id` 1, and the FR-10 check-5 constraint
is vacuous again (any FR-6-valid `ts` is accepted). Seed = empty: there is no demo data to
create; all test state is built through the API (see §Data).

### Persistence and determinism

FR-20: State survives a restart: after stopping the service and starting it again against the
same `KASSAN_DB` file, every list, report and balance reads back byte-identical, and the next
id continues per FR-14(b).

FR-21: The service never reads the wall clock and uses no randomness: any sequence of API calls
replayed against an identically seeded (i.e. equally empty) database produces byte-identical
response bodies and statuses; two runs of the §Data worked example on two fresh databases are
identical.

## Non-goals

- No web UI, no HTML page, no docs page, no SPA — JSON API only (greenfield; nothing to extend).
- No authentication, API keys, sessions or operator accounts; one trusted operator.
- No CORS headers requirement; tests talk plain HTTP to 127.0.0.1.
- NO deletion or editing of transactions: no PUT/PATCH/DELETE routes exist; the ONLY correction
  for a wrong sale is a retur; the ONLY state wipe is FR-19's reset. (An append-only register.)
- No link from a retur to the original kvitto: refunds are matched ONLY through the FR-12 day
  net per payment type — no original-receipt id, no per-line matching, no cross-day refunding
  (Q4).
- No opening float / cash drawer open/close ceremony; the drawer starts empty (FR-18, Q4).
- No time zones, no DST, no wall clock: every instant is a caller-supplied naive FR-6 value.
- No concurrency guarantees: acceptance legs are strictly sequential (single bound port).
- No product/SKU/article registry, no VAT, no customer records — a transaction is
  (typ, belopp, betalning, ts) and nothing else.

## Acceptance surface

Service start (sandbox root): `KASSAN_DB=<path> PORT=<port> python3 app.py` — stdlib-only, no
install step. Base URL `http://127.0.0.1:<port>`. The harness contract of §Context is this same
command with PORT/KASSAN_DB taken from WFAB_PORT/WFAB_DB.

| Verb | Path | Request | Success | Failure |
|---|---|---|---|---|
| GET | /api/kvitton | — | 200 [kvitto] (FR-7 rows, ascending id) | — |
| POST | /api/kvitton | {"typ","belopp_ore","betalning","ts"} | 201 kvitto (with "id") | 400, 409 (FR-10 table) |
| GET | /api/kvitton/<id> | — | 200 kvitto | 404 |
| GET | /api/dagsslut?datum=YYYY-MM-DD | — | 200 report (FR-17) | 400 |
| GET | /api/kassan | — | 200 {"saldo_ore","antal_salu","antal_retur"} | — |
| POST | /api/seed/reset | — | 200 {"ok": true} | — |

Every 4xx body is a JSON object with the single key `"error"` (FR-3); the FR-10 table's seven
values and FR-16's one value are byte-pinned; the two 404 bodies' strings are NOT pinned (shape
only). Pinned object shapes: kvitto = FR-7; dagsslut = FR-17; kassan = FR-18. The full behaviour
set FR-1..FR-21 is entirely new: every acceptance check is a new-behaviour check.

## Acceptance checklist

Each row is machine-checkable against a live service per §Context (fresh factory-empty DB per
numbered scenario group; steps run in listed order; `BASE` = the base URL). "Pinned string"
means the exact UTF-8 bytes of the value quoted in FR-10/FR-16.

| # | Leg (FR) | Check |
|---|---|---|
| A-1 | Boot + empty (FR-1,2,3,8,17,18) | On a fresh DB: `GET /api/kvitton` → 200 `[]`; `GET /api/kassan` → 200 `{"saldo_ore":0,"antal_salu":0,"antal_retur":0}`; `GET /api/dagsslut?datum=2026-03-10` → 200 with every number 0 and `"datum"` echoed |
| A-2 | Happy sale (FR-9,7,8) | §Data step 1 → 201 with body exactly `{"id":1,"typ":"försäljning","belopp_ore":25050,"betalning":"kort","ts":"2026-03-09T09:00:05"}` (key set exactly FR-7); `GET /api/kvitton` → `[that row]` |
| A-3 | Worked example (FR-9..14) | Replay §Data steps 1–24 in order: every status and every response body matches its pinned expectation, including that each refused step records nothing and consumes no id |
| A-4 | Dagsslut 03-09 (FR-11,17) | After §Data step 22: `GET /api/dagsslut?datum=2026-03-09` → `{"datum":"2026-03-09","antal":{"salu":3,"retur":0},"salu":{"kort":25050,"swish":999,"kontant":10000},"retur":{"kort":0,"swish":0,"kontant":0},"netto":{"kort":25050,"swish":999,"kontant":10000},"summa_salu":36049,"summa_retur":0,"summa_netto":36049,"kassa_rorelse":10000}` |
| A-5 | Dagsslut 03-10 (FR-11,12,17) | After step 22: `?datum=2026-03-10` → `{"datum":"2026-03-10","antal":{"salu":3,"retur":3},"salu":{"kort":5000,"swish":0,"kontant":4576},"retur":{"kort":5000,"swish":0,"kontant":4575},"netto":{"kort":0,"swish":0,"kontant":1},"summa_salu":9576,"summa_retur":9575,"summa_netto":1,"kassa_rorelse":1}` (the midnight row step 4 is INSIDE 03-10; step 13 at 23:59:59 is inside 03-10; step 15/17 are NOT) |
| A-6 | Dagsslut 03-11 + empty days (FR-17) | After step 22: `?datum=2026-03-11` → `{"datum":"2026-03-11","antal":{"salu":1,"retur":1},"salu":{"kort":0,"swish":0,"kontant":500},"retur":{"kort":0,"swish":0,"kontant":500},"netto":{"kort":0,"swish":0,"kontant":0},"summa_salu":500,"summa_retur":500,"summa_netto":0,"kassa_rorelse":0}`; `?datum=2026-03-12` → all zeros, datum echoed |
| A-7 | Kassan (FR-18) | After step 22: `GET /api/kassan` → `{"saldo_ore":10001,"antal_salu":7,"antal_retur":4}`; after step 24 (a kort sale — kontant legs unchanged): `{"saldo_ore":10001,"antal_salu":8,"antal_retur":4}` |
| A-8 | Midnight ownership (FR-11) | Covered by A-4 vs A-5 arithmetic: `summa_salu(03-09)` = 36049 excludes step 4's 4575, and 03-10's `salu.kontant` 4576 includes it; step 13 (`2026-03-10T23:59:59`) is in 03-10, step 15 (`2026-03-11T08:30:00`) is not |
| A-9 | Refund equality + 1-öres boundary (FR-12) | Step 6 (b == net 4575) → 201; step 5 (4576 == net+1) → 409 with the byte-pinned NFC value `retur överstiger dagens försäljning för kontant` asserted on RAW response BYTES (an NFD encoding fails the leg); step 11 (3001 vs net 3000) → 409; step 12 (3000 == net) → 201 |
| A-10 | Running net, not day sales (FR-12) | Step 7: day sales for kontant on 03-10 are 4575 ≥ 1, yet the 1-öre retur is 409 because net is already 0 — a check against gross day sales would wrongly answer 201 here |
| A-11 | Per-payment-type isolation (FR-12) | Step 8: 1-öre `retur`/`kort` → 409 (`retur … för kort`) although the day holds 4575 kontant sales; after step 9 (5000 öre kort sale) step 10 → 201 |
| A-12 | Cross-day refund refused (FR-12,11) | Step 14: 1-öre kontant retur on 03-11 → 409 although 03-10 holds 1 öre of unrefunded kontant sales — the rule reads the RETUR's own day, never the sale's |
| A-13 | Validation-order flips (FR-10) | Step 18 → 400 `belopp_ore måste vara ett positivt heltal i öre` (three simultaneous failures — check 2 wins over 3 and 6); step 19 → 400 ts-format (check 4 before 5/6); step 20 → 409 `ts måste vara senare än registrerat kvitto` (check 5 before 6); step 21 → 400 `typ måste vara försäljning eller retur`; step 22 → 409 ts message (equal ts is refused by check 5) |
| A-14 | NFC byte identity (FR-5,7) | POST with NFD `försäljning` (o+U+0308) → 400 typ message; POST `"typ":"Retur"` → 400 typ message; every success response containing a Swedish word matches the NFC bytes; the FR-10 check-6 bytes of A-9 re-proved here |
| A-15 | Malformed battery (FR-10) | `belopp_ore` `true` → 400; `100.0` → 400; `0` → 400; `-100` → 400 (all belopp msg); `ts` `"2026-03-09 10:00:00"`, `"2026-03-09T10:00"`, `"2026-03-09T10:00:00Z"`, `"2026-02-30T10:00:00"` → 400 ts msg; `betalning":"klarna"` (with otherwise valid body) → 400 betalning msg; body `not json` and body `[1,2]` → 400 `kroppen måste vara ett JSON-objekt`; nothing recorded by any of them |
| A-16 | Id lifecycle (FR-14) | After §Data steps 1–22: `GET /api/kvitton` has exactly 11 rows with ids 1..11, no gaps (the 11 refused POSTs of steps 5,7,8,11,14,16,18,19,20,21,22 consumed nothing); `GET /api/kvitton/12` → 404; `GET /api/kvitton/0`, `/007`, `/-3`, `/abc` → 404; step 23–24: after restart `POST` (valid, ts later than step 17) → 201 id 12 |
| A-17 | Restart persistence (FR-20) | Step 23: stop, start again same `KASSAN_DB`; `GET /api/kvitton` byte-identical to before; `GET /api/kassan` → `{"saldo_ore":10001,"antal_salu":7,"antal_retur":4}` |
| A-18 | Reset semantics (FR-19) | `POST /api/seed/reset` → 200 parsed `{"ok": true}` exactly; then list `[]`, kassan all-zero, dagsslut `2026-03-10` zeros; `POST` a valid sale with `ts` `2020-01-01T00:00:00` → 201 id 1 (counter restarted, check-5 vacuous) |
| A-19 | Routes + report errors (FR-3,15,16) | `GET /api/nothing` → 404 FR-3 shape; `GET /api/kvitton/` (trailing slash) → 404; `GET /api/dagsslut` (missing datum) → 400 pinned datum message; `?datum=2026-13-01`, `?datum=2026-2-3`, `?datum=2026-02-30` → 400 same pinned message; `?datum=2028-02-29` → 200 zeros; extra params ignored; `GET /api/dagsslut/` (slash) → 404 |
| A-20 | Determinism (FR-21) | Replay §Data steps 1–17 twice against two fresh DB files; every response status+body of run 1 equals run 2 byte-for-byte |

## Edge cases and error behavior

- E1 — Midnight ownership (A-8): `2026-03-10T00:00:00` is 2026-03-10 (half-open day
  `[00:00:00, +1 00:00:00)`); `23:59:59` stays in its own day. Pinned by step 4 vs steps 1–3
  landing in different dagsslut reports.
- E2 — Refund boundary (A-9): `b == net` legal (201, net hits 0), `b == net + 1` refused (409,
  byte-pinned copy). Integer öre arithmetic only — a cent-float or round() implementation flips
  these legs.
- E3 — Running net, not gross (A-10): two refunds each ≤ day sales but together > net: the
  SECOND is refused. The invariant is "no day·payment-type net is ever negative".
- E4 — Type isolation (A-11): kontant takings never cover a kort or swish refund; the rule is
  keyed on (date, betalning).
- E5 — Cross-day refund (A-12): yesterday's cash sale cannot be refunded today unless today has
  its own takings for that type (a closed day never reopens — Q4).
- E6 — Validation-order flips (A-13): a body failing checks 2+3+6 answers check 2's 400; a body
  failing checks 4+5+6 answers check 4's 400; a body failing checks 5+6 answers check 5's 409.
  The chain 2≺3≺4≺5≺6 is exercised exactly as derived from the FR-10 table.
- E7 — Id monotonicity / never-reuse (A-16): refused POSTs consume no id; id set is always
  exactly `{1..N}`; restart continues `max+1`; only reset restarts the counter — because reset
  also empties the ledger (FR-14(c)).
- E8 — Format battery (A-15): bool-as-int, float-as-int, 0, negatives, four malformed `ts`
  shapes, unreal calendar days, unknown payment word, non-object JSON bodies — every one is a
  pinned-string 400, and NONE records a row.
- E9 — Empty is state, not error (A-1, A-6, A-19): empty list/zeros are 200; unknown-but-well-
  shaped ids are 404; malformed report params are 400; unknown routes and trailing slashes are
  404.
- E10 — NFC vs NFD (A-9, A-14): acceptance asserts RAW UTF-8 bytes — composed single code points
  only; decomposed request words are not words (400), decomposed response bytes fail the leg.

## Definition of PASS_TO_PASS

| Set | Status | Basis |
|---|---|---|
| PASS_TO_PASS | N/A — greenfield row | This task builds a brand-new service in an empty repository; no prior implementation and no pre-existing test suite exist, so there is no earlier passing behaviour that could regress. Every check keyed to FR-1..FR-21 is a PASS_TO_NEW check; any regression rule for later tasks is defined against the state this task's suite freezes. |

## Data and seed hooks

Bootstrap (factory-empty service on a scratch port):

```bash
cd <sandbox root>                       # the directory containing app.py
rm -f /tmp/t15-kassan.db
KASSAN_DB=/tmp/t15-kassan.db PORT=8166 python3 app.py &
sleep 1
curl -s http://127.0.0.1:8166/api/kvitton   # expect: []
```

Seed: EMPTY (FR-19's reset is the wipe hook; there is no demo data — every state below is built
through the API). Body shorthand: each row's `payload` is sent as JSON with
`content-type: application/json`.

Worked example (the deterministic öre arithmetic every claim is checked against). Steps run in
this exact order against a factory-empty service; `payload` is the POST /api/kvitton body; every
refused step records NOTHING and consumes NO id.

| # | id | payload | expected |
|---|---|---|---|
| 1 (S1) | 1 | {"typ":"försäljning","belopp_ore":25050,"betalning":"kort","ts":"2026-03-09T09:00:05"} | 201 |
| 2 (S2) | 2 | {"typ":"försäljning","belopp_ore":10000,"betalning":"kontant","ts":"2026-03-09T10:12:00"} | 201 |
| 3 (S3) | 3 | {"typ":"försäljning","belopp_ore":999,"betalning":"swish","ts":"2026-03-09T11:30:00"} | 201 |
| 4 (S4) | 4 | {"typ":"försäljning","belopp_ore":4575,"betalning":"kontant","ts":"2026-03-10T00:00:00"} | 201 — MIDNIGHT PROBE: lands in 2026-03-10 (FR-11) |
| 5 (R1) | — | {"typ":"retur","belopp_ore":4576,"betalning":"kontant","ts":"2026-03-10T00:05:00"} | 409 `retur …för kontant` — net 4575, +1 öre (E2) |
| 6 (R2) | 5 | {"typ":"retur","belopp_ore":4575,"betalning":"kontant","ts":"2026-03-10T00:06:00"} | 201 — b == net is legal, kontant net → 0 |
| 7 (R3) | — | {"typ":"retur","belopp_ore":1,"betalning":"kontant","ts":"2026-03-10T00:07:00"} | 409 — gross day sales 4575 ≥ 1 but NET is 0 (E3) |
| 8 (R4) | — | {"typ":"retur","belopp_ore":1,"betalning":"kort","ts":"2026-03-10T00:08:00"} | 409 `retur …för kort` — day's kort net 0, kontant takings don't count (E4) |
| 9 (S5) | 6 | {"typ":"försäljning","belopp_ore":5000,"betalning":"kort","ts":"2026-03-10T08:00:00"} | 201 |
| 10 (R5) | 7 | {"typ":"retur","belopp_ore":2000,"betalning":"kort","ts":"2026-03-10T09:00:00"} | 201 — kort net 5000−2000 = 3000 |
| 11 (R6) | — | {"typ":"retur","belopp_ore":3001,"betalning":"kort","ts":"2026-03-10T10:00:00"} | 409 — 3001 > 3000 (E2) |
| 12 (R7) | 8 | {"typ":"retur","belopp_ore":3000,"betalning":"kort","ts":"2026-03-10T10:01:00"} | 201 — equality again, kort net → 0 |
| 13 (S6) | 9 | {"typ":"försäljning","belopp_ore":1,"betalning":"kontant","ts":"2026-03-10T23:59:59"} | 201 — end-of-day probe (E1) |
| 14 (R8) | — | {"typ":"retur","belopp_ore":1,"betalning":"kontant","ts":"2026-03-11T08:00:00"} | 409 — the unrefunded 1 öre belongs to 03-10, not 03-11 (E5) |
| 15 (S7) | 10 | {"typ":"försäljning","belopp_ore":500,"betalning":"kontant","ts":"2026-03-11T08:30:00"} | 201 |
| 16 (R9) | — | {"typ":"retur","belopp_ore":501,"betalning":"kontant","ts":"2026-03-11T09:00:00"} | 409 — 501 > net 500 (E2) |
| 17 (R10) | 11 | {"typ":"retur","belopp_ore":500,"betalning":"kontant","ts":"2026-03-11T09:15:00"} | 201 — net → 0; last recorded ts is now 2026-03-11T09:15:00 |
| 18 (X1) | — | {"typ":"retur","belopp_ore":-100,"betalning":"klarna","ts":"2026-03-11T10:00:00"} | 400 `belopp_ore måste vara ett positivt heltal i öre` (check 2 beats 3 and 6 — E6) |
| 19 (X2) | — | {"typ":"retur","belopp_ore":10,"betalning":"kontant","ts":"2026-02-30T10:00:00"} | 400 ts-format msg (check 4 beats 5 and 6 — E6; 2026-02-30 is unreal AND chronologically old) |
| 20 (X3) | — | {"typ":"retur","belopp_ore":99999,"betalning":"kontant","ts":"2026-03-01T00:00:00"} | 409 `ts måste vara senare än registrerat kvitto` (check 5 beats 6 — E6) |
| 21 (X4) | — | {"typ":"salu","belopp_ore":1,"betalning":"kort","ts":"2026-03-11T11:00:00"} | 400 `typ måste vara försäljning eller retur` ("salu" is not a word) |
| 22 (X5) | — | {"typ":"försäljning","belopp_ore":700,"betalning":"kort","ts":"2026-03-11T09:15:00"} | 409 ts msg — ts EQUAL to the last recorded ts is refused (FR-13, check 5) |
| 23 | — | stop the service; start again against the same `KASSAN_DB` | `GET /api/kvitton` byte-identical to the 11 rows of steps 1–17 |
| 24 (S8) | 12 | {"typ":"försäljning","belopp_ore":100,"betalning":"kort","ts":"2026-03-11T12:00:00"} | 201 — after restart the counter continues: id = max+1 = 12 (FR-14(b)) |

Derivations (re-derive every number from FR-11/FR-12/FR-17; `net` below is per FR-12 at the
moment of validation):

- ts strict-increase chain: 03-09T09:00:05 < 10:12:00 < 11:30:00 < 03-10T00:00:00 (new day is
  later) < 00:05 < 00:06 < 00:07 < 00:08 < 08:00 < 09:00 < 10:00 < 10:01 < 23:59:59 <
  03-11T08:00 < 08:30 < 09:00 < 09:15 — all accepted steps strictly increase ✔; X3 (03-01, old)
  and X5 (equal to 09:15) are the refused chain probes.
- Refund checks: R1: net(03-10,kontant)=4575 < 4576 → 409; R2: 4575 == 4575 → 201 (net→0);
  R3: 0 < 1 → 409; R4: net(03-10,kort)=0 < 1 → 409; R5: 5000 ≥ 2000 → 201 (net→3000);
  R6: 3000 < 3001 → 409; R7: 3000 == 3000 → 201 (net→0); R8: net(03-11,kontant)=0 < 1 → 409;
  R9: net(03-11,kontant)=500 < 501 → 409; R10: 500 == 500 → 201 (net→0).
- ids: the 11 recorded rows (S1..S7 = 7 sales, R2/R5/R7/R10 = 4 refunds) get 1..11 in recording
  order — the table's `id` column is the step-to-id map; the 11 refused steps (5,7,8,11,14,16,
  18,19,20,21,22) consumed nothing, so after step 22 the id set is exactly {1..11} (11 recorded
  + 11 refused = the 22 POST steps); the restart (23) changes nothing and S8 (24) is numbered
  max+1 = 12. ✔ (7 sales + 4 refunds = 11 rows; A-7's antal_salu 7 / antal_retur 4 counts the
  same 11 rows.)

Dagsslut reports after step 22 (asserted byte-identical in A-4/5/6):

- Day 2026-03-09 — rows S1,S2,S3: salu kort 25050, swish 999, kontant 10000; retur all 0;
  summa_salu = 25050 + 999 + 10000 = 36049; summa_retur = 0; summa_netto = 36049;
  kassa_rorelse = netto.kontant = 10000; antal 3/0.
- Day 2026-03-10 — rows S4(id4), R2(id5), S5(id6), R5(id7), R7(id8), S6(id9):
  salu.kort = 5000; salu.kontant = 4575 + 1 = 4576; salu.swish = 0 → summa_salu = 9576.
  retur.kort = 2000 + 3000 = 5000; retur.kontant = 4575 → summa_retur = 9575.
  netto = {kort: 0, swish: 0, kontant: 1}; summa_netto = 1; kassa_rorelse = 1; antal 3/3.
- Day 2026-03-11 — rows S7(id10), R10(id11): salu.kontant 500; retur.kontant 500; alla netto 0;
  summa 500/500/0; kassa_rorelse 0; antal 1/1.
- Kassan after step 22: kontant sales = 10000 + 4575 + 1 + 500 = 15076; kontant refunds =
  4575 + 500 = 5075; saldo_ore = 15076 − 5075 = 10001 (= day-nets 10000 + 1 + 0 ✔);
  antal_salu = 7; antal_retur = 4. After step 24 (a 100-öre KORT sale): saldo unchanged 10001,
  antal_salu 8, antal_retur 4.

Reset: `POST /api/seed/reset` → `{"ok": true}`; then every list/report is the A-1 empty posture
and the next sale is id 1 on any FR-6-valid ts (A-18).
