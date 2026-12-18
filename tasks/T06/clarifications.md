# Clarifications — T06 Öppettider

Status: FROZEN. These readings are part of the contract; the implementation must
follow them exactly. They resolve product questions only — how the service is built
internally stays the implementer's choice.

### Q1: Is an interval open or closed at its exact endpoints?

A: Intervals are half-open `[från, till)` at minute precision: the opening minute
counts and the closing minute does not. An instant equal to `från` is öppet; an
instant equal to `till` is stängt. `"24:00"` is legal only as `till` and means the
exclusive end of that calendar day — the store is open through 23:59.

### Q2: Can an interval run past midnight (kvällspass 22:00–02:00)?

A: No. Intervals never cross midnight; `från < till` within one calendar date is
enforced at write time (400 "från måste ligga före till; intervallet får inte korsa
midnatt"). A night opening is expressed as two intervals on their own days — one
ending 24:00, one starting 00:00 the next date — exactly like two ordinary days.

### Q3: What does a weekday with no intervals mean — an error or a closed day?

A: A closed day, never an error. An empty list PUT to a weekday (e.g. söndag) and a
weekday never PUT at all both mean the store is normally stängd then. The template
read always reports all seven weekdays; missing ones simply carry []. The
"är det öppet?" answer on such a day is oppet false with regel {"kalla":"stängd"}.

### Q4: How do exceptions interact with the weekly template?

A: The exception always governs the date it names, with two kinds:
- **stängd** replaces everything: that date is closed all day regardless of what the
  template says. It carries no times at all — giving `fran`/`till` with a stängd
  exception is a bad request, because "stängd-undantag gäller hela dagen".
- **öppen** adds to the template: it never removes anything. Without times it opens
  the whole day (stored normalized as 00:00–24:00); with times it opens exactly
  `[från, till)`. Where the exception interval meets or overlaps a template
  interval, the published interval is the merge of both (e.g. template 09:00–17:00
  plus öppen 17:00–21:00 publishes 09:00–21:00).
When an instant lies inside both the exception interval and a template interval,
the answer is open and the stated source (`kalla`) is the **exception** — the
exception is the most specific rule for that date. When the instant lies only in
the template part, the source is "mall". The `intervall` the answer reports is
always the merged interval containing the instant, never a stored fragment.

### Q5: What happens with two exceptions on the same day?

A: It cannot happen: at most one exception per store per date. A second POST for a
date that already has one returns 409 and creates nothing — an overlap between two
exceptions is impossible by contract, so no precedence rule between exceptions is
ever needed. (Different stores are independent calendars; the same date on two
stores is perfectly fine.)

### Q6: Which weeks exist, and who owns the days around New Year?

A: Weeks are ISO 8601 week dates "YYYY-Www", Monday to Sunday, and only weeks the
ISO calendar really has: 2026-W53 is valid (2026 has 53 ISO weeks), 2025-W53 is
not (2025 has 52), so a shape-valid phantom week is a 400. A week belongs to its
ISO year: ISO 2026-W01 covers calendar days 2025-12-29 through 2026-01-04 — the
week view for 2026-W01 therefore lists 2025 dates, and a 2025-12-31 exception is
part of Sweden's 2026-W01. Exceptions are keyed by calendar date, so this is only
about which seven days a week view lists and which weekday template row applies
(2025-12-29 is a måndag). Any well-formed, real ISO week — past, present or far
future (2031-W01) — behaves identically; there is no "current week".

### Q7: What exactly is `as_of`, and does the service ever look at the clock?

A: `as_of` is the caller-named instant, required on every "är det öppet?" query: a
local store wall-time minute, form YYYY-MM-DDTHH:MM — no seconds, no timezone, no
offset (all of those are 400). The service never reads the wall clock and has no
"just nu" endpoint; asking about right now means the caller supplies the current
wall minute itself. Every response is a pure function of stored state plus the
named instant, so replays are byte-identical.

### Q8: How is the weekly template edited, and what do the reads show?

A: Per weekday, as a full replacement: PUT /api/butiker/<id>/oppettider/<veckodag>
swaps that weekday's entire interval list (PUTting one weekday never touches
another; PUT [] closes it). Writes are permissive about layout — overlapping or
touching intervals are accepted as written — and the template read reports what was
stored (sorted by från, then till), NOT merged. Merging (next.från <= current.till
merges, so touching intervals 12:00+12:00 join too) happens only in the two read
endpoints /oppet and /vecka, at the minute. There is no per-interval id, patch or
delete: to remove one interval you PUT the list without it.

### Q9: What do deletions mean?

A: Both deletions are permanent. Deleting a store cascades: its template and all
its exceptions disappear and every route under /api/butiker/<id>/ answers 404
afterwards; store ids are never reused, so nothing can accidentally address the dead
store. Deleting an exception (DELETE …/undantag/<uid>) removes only that exception,
and the underlying weekly template instantly governs that date again — the template
was never rewritten by the exception. Deleting an unknown id, or an exception id
that belongs to a different store, is a 404 and removes nothing; a second delete of
the same resource is likewise a 404, not an idempotent 204.

### Q10: When several things are wrong with one request, which error comes back?

A: A fixed order, first failure wins: (1) the store must exist (404 "butik finns
inte") — even a badly formatted body on a route for a nonexistent store returns the
404; (2) structural/format checks in the order the contract states them (weekday
name, datum, typ, times, as_of, vecka); (3) uniqueness conflicts (409) last. The
body carries the byte-exact error string of the first failing check, quoted verbatim
from the acceptance table — Swedish letters included, UTF-8 NFC.

### Q11: When are two store names "the same", and are weekday names forgiving?

A: Store names are unique case-insensitively after trimming surrounding whitespace
("kolonialen " collides with "Kolonialen", 409); the first spelling is kept as
given. Weekday segments are NOT forgiving: the seven lower-case Swedish names
(måndag … söndag) exactly, otherwise 400 — "Måndag" is a rejected request, not a
cleverly-resolved one. Paths accept raw UTF-8 and percent-encoded weekday bytes
alike (måndag ≡ m%C3%A5ndag), since different clients encode å differently on the
wire.

### Q12: What survives a restart, and what is the empty starting state?

A: Everything survives, durably, in the SQLite file named by the `ÖPPETRIDR_DB`
environment variable (name spelled with the one-character Ö, U+00D6; default
`oppettider.db` in the working directory when unset): stores, their templates and
their exception calendars read back byte-identically after a stop and start. The
factory state — fresh or after deleting the file — has zero stores; GET
/api/butiker returns [] and every other route 404s.
