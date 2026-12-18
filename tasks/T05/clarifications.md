# Clarifications — T05 Depotr

Status: FROZEN. These readings are part of the contract; the implementation must
follow them exactly. They resolve product questions only — how the service is built
internally stays the implementer's choice.

### Q1: What exactly is a valid timestamp, and what about Swedish summer and winter time?

A: Every instant is a naive calendar-wall value written exactly
`YYYY-MM-DDTHH:MM:SS` — four-digit year, month 01–12, a real day of that month, a real
time of day, seconds included. No timezone suffix, no UTC offset, no fractional
seconds: `2026-03-02T08:15`, `...Z` or `+02:00` are all 400. The service observes no
time zone and no daylight saving — arithmetic on two supplied instants is plain
difference, so a night when clocks jump simply costs the caller-supplied minutes. The
service never reads a wall clock; that is exactly why the statement's `as_of` is a
required parameter with no default (missing `as_of` is a 400). A badly shaped
timestamp is a format error (400); a well-shaped timestamp that the ledger's state
forbids (not strictly later than the plate's last event, exit at or before entry) is a
state error (409).

### Q2: Is recording the same event twice idempotent — what if a client retries?

A: There is no deduplication key and no idempotent replay. An event is a state
transition and the state machine itself refuses its repetition: a second entry while
the session is open returns 409, and an exit with no open session returns 409. A
refused event records nothing, so retrying a request that already succeeded can never
create a double event or double fee — exactly one 201 exists per event in the ledger.
The same 409 catches a second exit replayed after it already closed the session.

### Q3: Which license plates exist, and how is Unicode handled?

A: The plate alphabet is pinned to ASCII: after trimming surrounding whitespace and
uppercasing ASCII letters, the plate must match `^[A-Z0-9]{2,10}$` — two to ten
characters of A–Z and 0–9 only. Lowercase input is legal and stored uppercased
("abc123" becomes "ABC123" and every later call must use that form). Swedish letters
å, ä, ö and all other non-ASCII characters are NOT in the plate alphabet and return
400 — real Swedish plates use only A–Z and digits. Internal spaces, hyphens and dots
are rejected too: callers write "ABC123", never "ABC 123". A plate is unique
system-wide, not per garage, so `/api/plates/<plate>/...` addresses exactly one car,
and a holder name is free trimmed text with no uniqueness rule.

### Q4: When is the garage "full", and can the caller dodge the limit with timestamps?

A: Full means the number of currently open sessions in that garage has reached its
capacity. Open means recorded-and-not-yet-exited in the current ledger; it is not a
count of registrations, not an `as_of`-based count, and never a clock reading — the
entry that would be the (capacity+1)-th parked car returns 409 with the byte-pinned
copy `{"error":"Garaget är fullt"}` and records nothing. Timestamps cannot dodge it:
a refused entry stays refused even if its `ts` is earlier than an already-recorded
exit, because capacity reads the recorded state, not the instants. After a recorded
exit the next entry succeeds, and the refusal is observable in
`parked_count` on the garage detail endpoint.

### Q5: How is the fee for one stay computed — exactly, at the boundaries?

A: `minutes = floor((exit_ts − entry_ts) / 60 seconds)`, and the pinned table prices
it: 0–30 min → 0 SEK, 31–120 → 15, 121–240 → 30, 241–480 → 60, 481 and up → 95.
Every boundary is inclusive as written: exactly 30 minutes is free, 31 costs 15,
exactly 480 costs 60, 481 costs 95. A stay shorter than a full minute prices 0; an
exit at the entry's exact second is impossible (409 — instants must be strictly
later), so no negative durations exist. The fee is fixed once at exit and published
in that exit's response; it is never recomputed from a moved `ts` (events are
immutable).

### Q6: Which month is a stay billed to, and what does `as_of` mean in the statement?

A: A completed stay is billed to the calendar month that contains its EXIT instant —
so a car in on 2026-03-31 and out on 2026-04-02 appears in the April statement of the
plate, with its March entry timestamp shown. `as_of` is a data-freshness cutoff: the
statement is computed as if recorded events after `as_of` did not exist, and a session
whose exit is exactly at `as_of` counts (at-or-before). If at `as_of` the car is in
(entry at or before `as_of`, no exit at or before it), the statement carries it under
`open` as `{"entry_ts": ...}` and adds nothing for it to `total_minutes` or
`total_fee_sek`. Billed sessions are ordered by ascending entry instant; since a
plate's instants strictly increase, that order is unique — no ties are possible.

### Q7: What do the empty cases look like — is "no data" an error?

A: Empty collections are 200 responses, never 404s: the garage list and a garage's
registrations answer `[]`, a registered plate with no events answers `[]` from the
events endpoint, and a plate and month with nothing billed answers a zeroed statement
(sessions `[]`, both totals 0, `open` null) — even when `as_of` predates every event.
404 is reserved for genuinely unknown things: an unregistered plate, an unknown garage
id, an unknown route. A malformed parameter is always 400, never 404.

### Q8: What do the two deletes really delete?

A: Hard deletes, deliberately different from any "keep history" register. A garage
can only be deleted while it has no registrations at all; while any plate is
registered to it the delete returns 409 and changes nothing. A registered plate can be
deleted only after its session is closed — deleting a parked car's plate would free a
capacity slot by erasure, so that delete answers 409. A successful plate delete
removes the registration AND every event of that plate: afterwards its events and
statements are 404 and no later entry/exit call works for it; the statement history is
gone because statements are derived, not stored. The plate becomes free and may be
registered again, in any garage, like a new car. There is no restore.

### Q9: Do I need tie-breaking rules anywhere?

A: No — every ordering in this service is total by construction, and that is pinned
so a test never depends on luck: garages sort by ascending id, events by ascending
system-wide id (recording order), registrations by plate in ASCII byte order, billed
sessions by entry instant (strictly increasing per plate). Two events of one plate can
never share a timestamp (strictly-increasing rule), and two registrations can never
share a plate (system-unique rule), so no equal-key situation arises.

### Q10: How much of the error copy is contractual?

A: Every 4xx answers a JSON object with the single key `"error"` and a non-empty
string value, and the status code itself is always the contract. Exactly one copy is
byte-pinned because the driver at the gate sees it: the capacity refusal is
`{"error":"Garaget är fullt"}` (ä is U+00E4, encoded 0xC3 0xA4). All other error
strings may be any non-empty text a test must not assert on. An unknown route answers
404 with such a body; successful DELETEs answer 204 with no body at all.
