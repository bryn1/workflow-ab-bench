# Clarifications — T08 Lagerfifo

Status: FROZEN. These readings are part of the contract; the implementation must
follow them exactly. They resolve product questions only — how the service is built
internally stays the implementer's choice.

### Q1: Two batches of the same article share one batch date — which one is consumed first?

A: The one created first. The FIFO order key is exactly (datum ascending, batch id
ascending): the earlier date always goes out first, and among batches sharing one date
the lower (earlier-assigned) batch id goes out first — insertion order breaks the tie.
The remaining-batches listing (FR-18) uses the same key in the same direction. Dates are
compared as calendar values, never as display strings from the caller's locale.

### Q2: The CSV contains the same row twice (same article, date, qty, price) — does it count once or twice?

A: Twice. Import is bookwork, not a filter: every valid row creates its own batch,
duplicates included, and the shipment ledger sees two separate batches. Nothing is
deduplicated and no row ever edits an existing batch. Two identical rows of qty 25 put
50 pieces on the shelf as two batches of 25 — and if a shipment of 30 drains them, it
consumes 25 from the first and 5 from the second (each with its own line and cost).

### Q3: What happens when I delete an article that still has stock? And when it is empty?

A: With stock it refuses: DELETE returns 409 and NOTHING changes — no batches vanish,
no shipment history is touched, the stock stays. An empty article (remaining stock
exactly 0) deletes cleanly with 204: the article and its batch rows disappear, and
reading the article or its remaining-batches endpoint afterwards gives 404. Shipment
rows are immutable history: they keep the article name as copied at shipment time and
are never rewritten, so the ledger survives the delete untouched.

### Q4: Can I register a batch of zero pieces, or "ship" zero pieces, as a no-op?

A: No. Inbound quantity must be at least 1 (FR-14) and shipment quantity must be at
least 1 (FR-23): anything else — 0, negative, fractional, a boolean — is a 400 that
creates nothing. A zero-piece batch would poison the FIFO queue and a zero-piece
shipment would pollute the ledger with fake events; both are rejected outright rather
than accepted as quiet no-ops.

### Q5: Can a batch have a negative unit price (a credit, a return)?

A: No. Prices are non-negative money strings with exactly two decimals ("0.00" is the
floor and is legal — free goods exist). A negative value, a comma decimal, the wrong
number of decimals, or a JSON number instead of a string is a 400 that creates nothing
(FR-15). The same rule holds for the CSV "enhetspris_kr" column, whose bad rows skip
with the reason "felaktigt pris".

### Q6: What exactly is "below" the low-stock level?

A: Strictly below. An article alarms iff its total remaining stock is LESS THAN its
lowlarm_antal — equal is safe (a level of 30 with 30 pieces in stock is NOT on the
alarm list), one piece fewer is on it. A threshold of 0 can never alarm (stock can
never be below 0), and an article emptied to 0 with threshold ≥ 1 alarms. The alarm
list reads totals across all the article's remaining batches, never per-batch.

### Q7: When a shipment exceeds the stock — is anything shipped?

A: Nothing. The 409 with the exact Swedish message {"error": "Otillräckligt lager"} is
the whole story: the service checks the total first and only then consumes, so after a
refusal the batches hold exactly what they held before, no shipment row exists, and the
remaining-batches and alarm endpoints read exactly as before the attempt. No partial
consumption, no rolled-back-but-visible attempt, no id burned — a rejected shipment
leaves zero trace. (The message text is asserted verbatim for this 409 only; other 4xx
bodies carry a JSON `error` key whose text is not asserted.)

### Q8: How is money represented — can I send and receive "12.5" or a bare number?

A: No. Every money field on the wire is a STRING with exactly two decimals and a dot
separator ("3.50", "186.25"). Internally the service counts integer öre (1 kr = 100
öre): a line cost is qty × unit price in öre and COGS is the integer sum of the line
costs, rendered to the two-decimal string at the end. No binary floating-point
arithmetic touches money, so totals are exact and every result is recomputable by hand
in öre.

### Q9: Do batch dates have to be in the past? Does the service care what day it is?

A: The service never reads the wall clock at all. Batch dates are calendar facts the
caller supplies; a future date is perfectly legal and simply sorts later in the FIFO
queue. Dates must be real Gregorian calendar dates in YYYY-MM-DD form ("2026-02-30" is
a 400); there are no time zones and no "today" anywhere in the API. Same inputs in,
same outputs out — byte-identical, forever.

### Q10: Which batches appear in the remaining-batches list, and do shipment rows keep working after things disappear?

A: Only batches with remaining quantity greater than zero, each showing its REMAINING
qty (never the original inbound qty) in FIFO order. An emptied batch silently leaves
the list but is never erased from history: shipment `lines` are immutable snapshots
(batch id, date, unit price, cost at shipment time), so the ledger reads identically
forever even after an empty article's batches were deleted (Q3). Article matching (the
409 duplicate rule and the CSV's "artikel" column) uses one rule everywhere: trim
surrounding whitespace, then compare case-insensitively (Unicode casefold); the first
spelling recorded is the one stored and echoed back.
