# Clarifications — T15 Kassan

Status: FROZEN. These readings are part of the contract; the implementation must follow them
exactly. They resolve product questions only — how the service is built internally stays the
implementer's choice. The suite author cites these Q ids.

### Q1: Why integer öre, and why must an amount be ≥ 1?

A: Money crosses the wire as JSON integers counting öre (FR-4) because every sum in this service
is a reconciliation sum: integer addition is exact, so no rounding rule, no float-tolerance
clause and no binary-representation caveat is ever needed — every pinned number in §Data is
assertable exactly, and a float implementation that drifts by one öre is caught. Display strings
("250,50 kr") are out of scope entirely. Zero and negative amounts are rejected (400): a 0-öre
transaction carries no information and would let a client "record" empty rows, and a negative
sale is exactly what a `retur` row already models — one meaning per mechanism. `belopp_ore` must
be a JSON INTEGER literal: `true`/`false` are not integers (Python's bool-is-int trap is pinned
away), and `100.0` is a float and therefore 400 — accepting both forms would create two ways to
spell the same amount.

### Q2: Why is the day half-open `[00:00:00, next 00:00:00)`, and why does midnight belong to the new day?

A: Because a calendar day starts at midnight: a sale rung at exactly `2026-03-10T00:00:00` is the
new day's first transaction, not the old day's last (FR-11). The interval is half-open so
consecutive days are disjoint and jointly cover the timeline — a closed `[00:00:00, 23:59:59]`
form would create a one-second ownership limbo (`23:59:59.999` has no clock here, but the shape
of the rule must still be total). For the pinned fixed-width format `YYYY-MM-DDTHH:MM:SS` the
half-open interval is EXACTLY the string-prefix rule `ts[:10] == D`, so both readings always
agree — the spec pins the interval semantics and the prefix equivalence together (this is
acceptance leg A-8's discriminator: an off-by-one day window moves step 4's 4575 öre between the
03-09 and 03-10 reports and fails A-4/A-5).

### Q3: Why a running net for the refund rule instead of "refund ≤ day's sales"?

A: Because "≤ the day's gross sales" has a double-refund hole: with day sales 1000 öre, two
refunds of 800 each each individually pass a gross check, yet 1600 > 1000 can never leave the
drawer honestly. The pinned rule (FR-12) compares against `net(D,B) = day sales − day refunds`
for the same payment type, evaluated at validation time over recorded rows only, so the invariant
"is no (day, payment-type) net ever negative" holds for every report at every moment — that is
the reconciliation property a dagsslut report exists to guarantee. Equality with the net is legal
(the type can be refunded exactly to zero — step 6 and step 12 pin it); `net + 1` öre is the
refused boundary (steps 5, 11, 16).

### Q4: Why is a refund matched only to the SAME day's takings, and why can the drawer start at 0?

A: A dagsslut (day-close) report is a closing act: once a day's numbers are reported they must
not change retroactively, so a refund reopens no earlier day — it is checked against the day its
own `ts` falls in (FR-11 + FR-12; step 14 is the pinned cross-day refusal). There is deliberately
no original-receipt linkage (`orginal_id`-style keys are a Non-goal): matching refunds to
specific kvitto rows would demand per-line state this register does not model, and the day-net
rule already prevents the only harm a link exists to prevent (over-refunding). The cash drawer
starts at 0 because no opening-float ceremony exists (Non-goal); `GET /api/kassan` is therefore
exactly the cash ledger balance, and by Q3's invariant it can never be negative (FR-18 pins that
as observable).

### Q5: Why does the caller supply every `ts`, and why is the log globally strictly increasing?

A: The bench grades determinism, so the service reads no wall clock (FR-6, FR-21): every instant
arrives in the request, and the same call sequence always replays identically. The global
strict-increase rule (FR-13, check 5's 409) makes the ledger a single ordered timeline — that is
what a kassaregister is (you cannot insert yesterday's sale after closing) — and it buys two
pinning consequences for free: `ts` order == id order == recording order, so no report or list
ever needs a tie-break, and refunds can never be back-dated to dodge Q3/Q4's same-day rule. A
refused `ts` is a 409 (a state refusal) while a malformed `ts` is a 400 (a format refusal) — the
two error classes never mix. Equal-to-last is refused (step 22); the empty ledger accepts any
valid `ts` (step A-18 proves it after a reset).

### Q6: What exactly is the receipt-number lifecycle — when may numbers restart?

A: Receipt number IS the row `id` (FR-7). While any row exists, numbers are exactly `{1..N}`
(N = row count): assignment is `max(existing)+1` starting at 1, a refused POST consumes no
number (steps 5/7/8/… prove the gap-free id set in A-16), a restart continues from `max+1`
(step 24 proves it after a stop/start), and no number is ever reissued — no delete route exists,
so there is nothing to free a number. The one restart of numbering is `POST /api/seed/reset`:
it empties the ledger AND restarts the counter, because the reset's contract is API-
indistinguishability from a never-used fresh database — a database that kept a dead counter
across a full wipe would be observably different from a fresh file, which FR-19 forbids.
Storage of the counter (row, sequence table, or a computed max) is the implementer's choice;
only FR-14's observable rules bind.

### Q7: What is the Unicode posture — why NFC and why no normalization anywhere?

A: Byte identity. Every accepted word, echoed value and pinned error string is the NFC composed
form: `ö` is U+00F6 (UTF-8 bytes 0xC3 0xB6) and `ä` is U+00E4 (0xC3 0xA4) — single code points,
never letter + combining diaeresis U+0308. The service normalizes NOTHING (no
`unicodedata.normalize`, no casefolding — FR-5): the wire is checked byte-exact, so an NFD
`försäljning` is not a word (400) and an NFD-encoded error response fails the leg (A-9, A-14).
This is the deliberate discriminator: an implementation that "helpfully" NFC-normalizes request
text would accept NFD input (must be 400), and one whose framework emits decomposed text (or
non-JSON error bodies) fails the byte assertions. Full pinned byte string, FR-10 check 6 with
betalning `kontant`:
`retur överstiger dagens försäljning för kontant`
→ authoritative UTF-8 bytes: `72 65 74 75 72 20 c3 b6 76 65 72 73 74 69 67 65 72 20 64 61 67
65 6e 73 20 66 c3 b6 72 73 c3 a4 6c 6a 6e 69 6e 67 20 66 c3 b6 72 20 6b 6f 6e 74 61 6e 74`
(VERIFIED by `encode("utf-8")` on the NFC literal — the three `ö` are the `c3 b6` triples, the
one `ä` in `försäljning` is `c3 a4`). The suite asserts the parsed string equals the NFC
literal AND the raw body contains no `cc 88` (U+0308 combining diaeresis) sequence.

### Q8: Which error copy is contractual, and how do 400/404/409 split?

A: Every 4xx answers the single-key `{"error": <non-empty str>}` shape (FR-3). Byte-pinned (the
only assertable strings): the seven POST values of the FR-10 table and the one dagsslut value of
FR-16 — all lowercase-initial Swedish, NFC. The two 404 families (unknown route/trailing slash;
unknown or malformed `/<id>` segment) are shape-only assertions. The split is: 400 = the request
violates FORMAT (body, words, number, `ts` shape, `datum` shape); 404 = the request names
something that does not exist (route, id) or a segment that cannot name anything (`007`, `0`);
409 = the request is well-formed but the LEDGER state refuses it (ts not later, refund ceiling).
Empty results are never errors: empty lists, empty days and the empty drawer are 200 states
(A-1/A-6) — "no data" is an answer, not a fault.

### Q9: Why stdlib-only, and why exactly one file `app.py`?

A: The harness boot is `python3 app.py` with no install step (§Context, FR-1): a FastAPI/uvicorn
stack would make the sealed runner depend on which packages the sandbox image happens to hold —
an unpinned build dependency is exactly what a blind-graded bench cannot tolerate, so the
stdlib-only posture (matching sibling greenfield task T05) is chosen and pinned rather than
offered as a menu. One file keeps the "product decisions are yours, contract is pinned" split
clean: the builder chooses `http.server` handlers, threading model and SQLite schema; the suite
observes only the wire contract. (A multi-module layout beside `app.py` is allowed as long as
`python3 app.py` from the sandbox root boots the pinned contract — but nothing here needs it.)

### Q10: Why this validation order, and what flips does it pin?

A: The FR-10 table runs parse → `typ` → `belopp_ore` → `betalning` → `ts` format (the cheap,
context-free FORMAT checks, in body-key order) → ts monotonicity (one scalar state comparison) →
refund ceiling (an aggregate scan), and the FIRST failure answers alone — mixed-invalid bodies
therefore have exactly one response each, which is what makes A-13's legs decidable: a body
failing checks 2+3+6 answers the belopp 400; failing 4+5+6 answers the ts 400; failing 5+6
answers the ts 409. The rationale is cost ordering plus "format before state": the operator
fixing a typo'd payload should never first be told about a conflict that a format bug made
unmeasurable. The order is not arbitrary decoration: E6 names the three derivable flips and A-13
asserts them.
