# T16 — Biblioteket: clarifications (Q1–Q8)

These notes explain WHY the contract is pinned the way it is. None of them changes a
rule; every rule lives in spec.md only.

## Q1 — Why is the loan period exactly 28 days?

A four-week rhythm is what a one-shelf village library can actually police from
memory, and 28 divides a 4-week cycle evenly, so förfallodatum always lands on the
same weekday as utlånad_datum — an at-a-glance property the librarian uses. It is a
convention, not a natural law: the contract pins it as pure date arithmetic
(`utlånad_datum + timedelta(days=28)`, calendar days, DST irrelevant for dates) and
the worked example (2027-12-28 → 2028-01-25) locks the year-crossing case so no
implementation can drift into "4 weeks of 7×24 h from a timestamp".

## Q2 — Why is the deterministic seed EMPTY?

Two reasons. (1) Grading honesty: demo rows would let a broken service look alive
and would silently pre-load state that acceptance rows assume is absent — with an
empty factory seed, every row in the acceptance surface starts from a state it names
itself. (2) The donor corpus convention is that seeds exist only when the story
needs example data; here the story is the librarian's OWN data, which we must not
invent. `POST /api/seed/reset` therefore resets TO emptiness, which makes "reset"
and "fresh DB file" one single observable state.

## Q3 — Why is overdue STRICTLY less (due day itself is not overdue)?

The borrower holds the book the whole förfallodag — charging on the due day itself
would mean the loan ends at midnight at the START of the day it is due, which
contradicts how the librarian speaks ("återlämningsdagen räknas med"). So the first
late day is förfallodatum + 1 and `days_försenad = (as_of − förfallodatum).days ≥ 1`
falls out of the same rule as the inclusion test `förfallodatum < as_of`; one
strict inequality gives both, which is why the spec forbids `<=` forms.

## Q4 — Why is a duplicate ISBN legal?

In this domain `isbn` is cataloguing metadata, not the identity of a copy: the copy
identity is the bok row plus its `exemplar` count, and two purchases of the same
edition on different batches legitimately become two rows with different loan
histories (and a mis-entered ISBN must never block a real loan). Uniqueness would
add a failure mode (409 during busy check-in) with no operational gain, so the spec
pins duplicate ISBN as legal and lists ISBN validation as a non-goal.

## Q5 — Why bok-before-medlem, and "max tre lån" before "inga exemplar lediga"?

Order must be PINNED because a request can violate several rules at once and the
grader needs one decidable answer. Two existence checks run in the order the request
body names them (`bok_id` first) — the reading a writer picks without ceremony, so
implementations converge. Among business rules, the member-level cap is checked
before the copy-level availability because the cap is the member's property and the
message "max tre lån" is the more actionable answer for the person at the desk; the
spec pins the order (FR-13) precisely so the double-violation row (A-7) has a single
correct code+string.

## Q6 — Why pin "the manual-400 class" for non-integer path ids?

A stdlib `http.server` service has no router and no framework that turns
`int("abc")` into a 400 — an unpinned implementation either crashes with a 500
(valueError escapes), answers 404, or answers its own exception page. The contract
therefore pins the CLASS of the check, not a library: the handler must parse the
`<id>` path segment itself against `^(0|[1-9]\d*)$` and answer exactly
400 {"error": "ogiltigt id"}. "Non-int path ids" is decidable as an error row
(A-16: `abc` on GET/DELETE/returnera routes), and 0 is deliberately on the 400 side
because ids are positive integers — pinning the regex kills the off-by-one reading
without a separate rule.

## Q7 — The tier math, worked once in prose.

The fee is MARGINAL, like income tax: each day is priced by its own tier, not the
whole spell by the top tier. Reading the table literally: day numbers 1 through 14
cost 100 öre each, days 15 through 30 cost 200 öre each, every day from 31 upward
costs 300 öre each. So a d-day fine is 100·min(d,14) + 200·clamp(d−14, 0, 16) +
300·max(d−30, 0). Worked with the spec example, d = 60: the first 14 days add 1400;
days 15–30 are 16 days adding 3200; days 31–60 are 30 days adding 9000; total
1400 + 3200 + 9000 = 13600 öre = 13:60. Spot checks the grader can also use:
d=14 → 1400 (top of tier 1), d=15 → 1600 (one step of tier 2 on top of 1400, NOT
15·200=3000 — that is the flat-rate misreading this note kills), d=31 → 4900.

## Q8 — The NFD reading, spelled out.

The service treats `titel` and `isbn` as opaque byte sequences: what the client sent
is what is stored and echoed, with NO unicodedata normalization in either direction.
Consequence that EB-4 checks: the NFC string "ström" (precomposed ö, one code point)
and its NFD form (o + combining diaeresis U+0301, two code points) are DIFFERENT
strings for this service — as different for duplicate-legality as "a" and "b". This
is the cheap side of Q4's decision: since isbn is stored metadata and never a unique
key, normalization is pointless, and pinning "no normalization" removes the single
most common hidden dependency (an implicit NFC call) in a stdlib implementation.
