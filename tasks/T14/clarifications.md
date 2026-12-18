# T14 — Clarifications (product-level answers)

The board's answers to the open product questions for "Uthyrning av gemensamma utrymmen".
These complement `spec.md` and change no functional requirement; where a clarification fixes
a value, the FR pins it. Ambiguous seeds from the intent brief are answered with the board's
explicit reading (Q1–Q11 below); nothing here is left coin-toss.

## Q1 — Why is an EMPTY interval (`slut == start`) a 400 and not a 422?

Because the app already splits errors that way (the pattern the existing endpoints draw, and
this ticket keeps): a value that cannot be PARSED is a 422 (shape error), a well-formed
value whose MEANING is impossible in the domain is a 400 (the transactions POST already
answers 400 for constraint violations like a bad category/enhet id). `2026-02-10T18:00` and
`2026-02-10T18:00` are both perfectly formed datetimes — they just describe no time at all.
And an empty booking must be refused outright: a zero-length row would never conflict with
anything (the half-open rule gives `[t, t)` an empty overlap with every interval), so it
could squat in the history list and in the statistik as a free phantom minute-count of 0 —
noise the board never asked for. Refuse at creation: 400 `"bokningen kan inte vara tom —
slut måste vara senare än start"`.

## Q2 — Why is a BACKWARDS interval (`slut < start`) also 400 — and never swapped?

Same shape-vs-meaning line as Q1: both datetimes parse, the pair is meaningless → 400
`"start får inte vara efter slut"`. Silent normalization (swapping the pair, or extending
`slut` to midnight) is the tempting cousin of the typo and is forbidden: a booking that was
actually mistyped must surface as an error so the person fixes the real mistake, not as a
booking of a time window nobody chose. A double-typed date in a booking is a board-trust
question, so the API stays literal.

## Q3 — What exactly do the datetime and `fran`/`till` query validations mirror?

The app's EXISTING strict check, `is_valid_iso_date` in `app/r_tx.py`: exact shape via regex
AND a real calendar value via `fromisoformat` (`2025-13-01`, `2025-02-30` fail) — the same
discipline the CSV import already reuses. The brief said "domain.py dates": VERIFIED at HEAD
`9a9402f`, `app/domain.py` holds no date helper (it holds the ISO string-PREFIX idiom,
`datum[:4]`/`startswith`, which FR-7's month attribution mirrors); what must mirror is the
SEMANTICS, and the spec pins them (P-2). Extended from date to minute-datetime: exactly
`YYYY-MM-DDTHH:MM` — seconds, `Z`, UTC offsets, space separators all fail with the 422
shape message. No time zone exists anywhere in this app and none appears here: values are
naive wall-clock strings (the association operates in one locality; DST ambiguities resolve
as plain string comparisons — the existing date-only app has the same property). `fran`/`till`
on the calendar mirror TWO existing things: the format check above, and the order check
`fran > till` → 422 `"fran får inte vara större än till"` taken VERBATIM from
`GET /api/granskning` (P-3). `fran == till` is a legal empty window (200 `{"items": []}`),
mirroring Q1's philosophy in reverse: an empty QUERY window is a legitimate question
("finns något just nu?"), an empty BOOKING is not a legitimate fact.

## Q4 — Why is `kontaktperson` free text with no member foreign key?

Because guests book: the samlingslokal is booked for a BrF-medlemmens studentfest, a
family member, en extern hyresgäst på gästparkeringen — the person who stands behind the
booking is regularly NOT a registered member, and the members table holds the association's
RIGHTS HOLDERS, a different concept. Forcing an FK would make the honest use case impossible
and would silently break the day a member row is edited (member CRUD is PASS_TO_PASS-frozen;
an FK there would either block member deletes the existing contract allows or dangle). The
kontaktperson is therefore a NAME AS WRITTEN — free text, non-blank, stored verbatim, never
normalized, never resolved against `members`. The UI shows the string; no join, no autocomplete
into member rows. Consequence the board accepts: name spelling is the booker's responsibility.

## Q5 — May the same person hold several bookings? Same name on many rows?

Yes, freely. There is no per-person limit, no dedup on `kontaktperson`, no "one active
booking per name" rule. Two board members booking "Anna Lindqvist" for two different weeks
is normal; the SAME person legitimately holds the local and the groventre the same evening.
Identity in this feature lives in the utrymme and its interval, never in the name — the only
uniqueness anywhere is `utrymmen.namn` (Q6) and the conflict rule (same utrymme, same time,
both bekräftad). Any future "your bookings" feature is out of scope for this ticket.

## Q6 — Is `namn` uniqueness Unicode/case-sensitive exactly how?

CODE-POINT EXACT, CASE-SENSITIVE — pinned and PROVEN (P-5): the clone's schema sets no
COLLATE clause anywhere (`git grep -i COLLATE` → zero hits), so every UNIQUE runs on
SQLite's default BINARY collation, re-verified 2026-12-18 on stdlib sqlite3: after
`"Samlingslokalen"`, the string `"samlingslokalen"` INSERTs fine (different name!), NFC
`"Gästparkering"` vs its NFD decomposition INSERT as two distinct rows, and only a
byte-identical repeat raises IntegrityError → 409 `"namn <Namn> finns redan"`. This is
DELIBERATE and consistent: the app's only other UNIQUE (units.beteckning) behaves the same
way, and case-insensitive/fuzzy identity would make a typo'd near-duplicate invisible
(`Samlingslokalen` vs `SamlingsLokalen` silently merging into one registry entry is worse
than one extra visible row). The å/ä/ö CASE FOLD that T03's surname matching uses is a
MATCHING rule for bank text, not an identity rule — it does NOT extend here. The board's
corollary: two visually-similar names are one extra row to notice, never one lost room.

## Q7 — The status machine in product words: cancel is forever.

`bekräftad → avbokad` is the ONLY status transition (one-way, one step). Cancellation
answers **204** and the row SURVIVES as `"avbokad"`: the association keeps the history of
who booked what and when (the list endpoint shows avbokade rows precisely for that), while
the freed TIME — and only the time — becomes re-bookable, so a re-POST of the identical
interval is a clean 201 (worked example step 7). An avbokad row can NEVER be re-confirmed:
409 `"bokningen är avbokad — gör en ny bokning i stället"`. Why no revive path? Because the
row's identity is the old negotiation — reviving it would have to decide, silently, whether
the slot is still free (it may now belong to someone else) — while "make a new booking"
answers exactly that question against current data, honestly, in one step, and leaves the
cancellation in history too. Re-avbokande an already avbokad row is likewise 409 (state
already reached; never a silent 200 — the board must not learn "twice cancelled is free").
Avbokade rows are invisible everywhere except the history list: no conflict, no calendar,
no statistik.

## Q8 — Why half-open `[start, slut)` and not closed intervals?

Because the calendar is back-to-back. The local is cleaned 18:00–19:00 and the fest starts
19:00: with closed intervals `19:00 ∈ [18:00,19:00] ∩ [19:00,…]` the board could not book
adjacent slots at all — every real evening would 409 against its own predecessor. The
half-open convention (the standard scheduling answer: the end minute belongs to the NEXT
booking, not the current one) makes `previous.slut == next.start` the ONE adjacency seam
the rule allows, and it is a strict-boundary behavior the sealed tests probe from both
sides (worked example steps 3 and 14: seam 18:30 re-uses legal, and the calendar window
seams exclude `slut == fran` / `start == till`). The whole ticket uses exactly ONE overlap
expression — `a'.start < a.slut AND a.start < a'.slut` — for conflicts AND for the calendar
window; one mechanism, two uses.

## Q9 — Deleting a utrymme: the future guard, `as_of`, and why history cascades.

A utrymme whose future belongs to people cannot vanish: while ANY bekräftad booking of it
has `slut` strictly after the reference instant (an in-progress booking counts — its slut
is still ahead), deletion is 409 `"utrymmet har framtida bokningar"`. The reference is the
`as_of` query parameter (strict FR-4 format) defaulting to the server's now — the same
determinism hook T04's `as_of` established, and every sealed leg passes it explicitly, so
no test depends on the wall clock (P-10; the default path is recorded out-of-scope, not
silently claimed). Boundary pinned strict (`slut > ref`): a booking ending exactly at the
reference is history at that minute (steps 15/15b probe one minute apart). When the guard
passes, the 204 cascade-deletes the utrymme's bokningar — INCLUDING all avbokad history
(pinned by the intent): deleting a room is the board's conscious "this room no longer
exists" act, and rows about a room nobody can book again would clutter every future list
with unactionable references; the freed `namn` may be reused. The 409-guard-first /
204-delete idiom mirrors the existing units delete (P-6); the units contract itself is
untouched because the new tables hold no FKs to `units`/`members` at all.

## Q10 — Which month does a booking belong to? Its start — whole, never split.

`statistik` attributes a booking to the calendar month of its `start` (the `YYYY-MM`
string prefix — the app's own prefix idiom, P-2) and counts its ENTIRE duration there.
`2026-02-28T23:00 → 2026-03-01T01:15` is February with all 135 minutes; March shows zero
of it. Why not split at the month seam? Because splitting would invent a rule nobody lives
by (the late-night event is booked FOR February's calendar; utilization per room answers
"how much of the room's February was committed", and the commitment was made in one piece)
and because a second mechanism — day/hour-level splitting — beside the one attribution
rule is exactly the duplicate-concern defect this fleet refuses. The same convention, once:
attribution by prefix, never by clock.

## Q11 — Why integer minutes as the truth, and `timmar` only as derived display?

Minute granularity comes from the format itself (`HH:MM`, no seconds): every duration is a
whole number of minutes, so `Σ` is EXACT INTEGER arithmetic — the statistic's truth lives
in `utnyttjade_minuter` (JSON int, asserted byte-exact, zero rounding anywhere).
`utnyttjade_timmar` is not a second stored fact but a derivation `minuter / 60` computed on
the response, and the acceptance examples (90 → 1.5, 135 → 2.25, 225 → 3.75, 285 → 4.75)
are exact binary fractions by construction; tests assert timmar against their own
recomputation of `min / 60` (same IEEE operation — tolerance zero, no `abs_tol` anywhere;
the float-noise amendment T04 needed is structurally avoided here). Only the UI formats for
humans; the API stays plain numbers, per the app's existing money discipline (the API is
never responsible for thousand-separators).

## Status wording in the UI

The interface language stays Swedish like the rest of the app. API values are the exact
lowercase words `bekräftad` / `avbokad` (raw UTF-8, å = U+00E5) in both directions — the
PATCH body takes the same word, no English synonyms, no "cancelled". The chips read
`Bekräftad` / `Avbokad`. The `typ` words are the exact lowercase `samlingslokal` /
`gästparkering` / `groventre`; the select shows Swedish labels `Samlingslokal` /
`Gästparkering` / `Groventre` and posts the lowercase word. No English strings exist
anywhere in the product.

## Rental never touches the bokföring (no-double-counting corollary)

No average, no fee, no transaction row is ever created from a booking — `uthyrning` is a
time-registry, not a money ledger. If the board later decides gästparkering costs money,
that income is bokfört through the existing Ekonomi routes like any other inflow; a second
money source inside the booking rows would make the books lie (same discipline T04/T12
established: the books are the only place money lives). Hence this ticket carries zero
money fields — the deliberate absence is a feature, see spec Non-goals.

## Feature-terms honesty note (mirrors the spec's Absence-proof)

The feature terms (`uthyrning`, `utrymme`, `utrymmen`, `avboka`, `deltagare`,
`kontaktperson`, `samlingslokal`, `gästparkering`, `groventre`, `bekräftad`) all grep to
ZERO hits at `9a9402f`; the plain word `bokning` exists exactly once — README prose about
the EXISTING bulk-avgifts-bookning (fee bookkeeping), not this feature — and the bare word
`namn` exists inside `members.fornamn/efternamn` and the FORENING json key. Both recorded
in the spec rather than glossed over, so the freeze trail is honest about what is new.
