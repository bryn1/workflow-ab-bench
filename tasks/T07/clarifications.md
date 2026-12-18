# Clarifications — T07 Snittberäknaren

Status: FROZEN. These readings are part of the contract; the implementation must
follow them exactly. They resolve product questions only — how the service is built
internally stays the implementer's choice.

### Q1: Is the grade-points table the official Swedish grading scale?

A: No, and it must never be treated as one. The table (A 20.0, B 18.0, C 16.0,
D 14.0, E 12.0, F 0.0) is invented for Snittberäknaren and pinned by the
specification itself: it is strictly monotone, complete (no other letters exist in
the service), and it is the entire numeric reality of the product. Nothing maps into
it and nothing maps out of it; nobody may "correct" it toward any real-world scale.
When a check needs the points for a letter, it reads them from the pinned table.

### Q2: What exactly is a "missing" grade, and how is it different from an F?

A: Missing means there is no record at all for that pupil-subject pair. A missing
grade is excluded from BOTH sums: it does not add points to the numerator and does not
add its hp to the denominator — the mean is always a mean over the graded subjects
only, never padded with zeros. An F is not missing: it is a real grade worth 0.0
points, and its subject's hp counts fully in the denominator, so a heavy F drags the
mean toward zero. A pupil with no grade records at all has mean null, total_hp 0 and
does not appear in the ranking; a pupil whose records are all F has mean 0.00 and
does appear in the ranking, at the bottom.

### Q3: How exactly is the mean rounded?

A: Round half-UP — every exact half rounds away from zero — on the exact quotient of
the two integer sums, never on a binary floating-point approximation, and the printed
value always carries exactly two decimal places. The pinned examples: an exact
quotient of 1.625 prints 1.63 (a half-even / banker's rule, which a naive round()
helper applies, would print 1.62 — that is not this contract); 2.675 would print
2.68; 13.125 would print 13.13; 104/9 = 11.5555… prints 11.56; 152/8 prints 19.00 —
two decimals even when the value is whole ("19.0" and "19" are both wrong tokens).
When the pupil has no rows the field is JSON null, not a number.

### Q4: What happens when a grade is entered twice for the same pupil and subject?

A: The second entry is refused with 409 and the first record stands untouched — no
silent overwrite, ever. To change a grade you address the existing row by its id
(PUT), and there last write wins: the row keeps its id and pupil/subject and simply
carries the new grade and its new points. A deleted row does not block a new row for
the same pair: after a delete, a fresh POST creates a brand-new row with a new id.

### Q5: How is the ranking ordered when two pupils have the same mean?

A: The primary key is the exact, unrounded quotient (the printed mean is display
only), descending. When the exact quotients are equal, pupils are ordered by their
stored name compared character by character by Unicode code point over the raw string
— case-sensitive and with no locale collation: "Alva" ranks above "Åke" ('A' U+0041
comes before 'Å' U+00C5), "Ada" ranks above "ada", and "Zoe" ranks above "ada"
('Z' U+005A < 'a' U+0061). Note the Swedish alphabet order is deliberately NOT used
(it would put Å last and would put Ada after Zoe). A still-remaining exact tie is
broken by the smaller pupil id first. Ranks are consecutive 1, 2, 3, … — no shared
ranks, no gaps.

### Q6: What does "godkänd" mean, and where exactly is the cut?

A: A grade is godkänd exactly when its points are at least 12.0. The cut is
inclusive: E sits exactly on it at 12.0 and is godkänd; only F is underkänd. The
per-pupil view publishes passed_count (how many rows are godkända) and all_passed
(true only when the pupil has at least one row and every row is godkänd — a pupil
with no rows is not "all passed"). The ranking includes every pupil with at least one
grade row regardless of passed status; godkänd status never filters the ranking.

### Q7: What does deleting a pupil or a subject actually destroy? And can a deleted name come back?

A: Both deletes cascade and are permanent: the pupil (or subject) disappears and
every grade row touching it is removed with it; the affected pupils' snitt views and
the ranking recompute immediately from the remaining rows, and nothing is soft-deleted
or hidden — recreating a deleted name later starts a brand-new record with a fresh id
and zero grades (name uniqueness ranges over currently existing records only). An
empty result is still valid data: GET lists return [], the snitt view of a pupil with
no rows returns mean null with total_hp 0, and the ranking lists only pupils who
actually have at least one row.

### Q8: Are names matched case-insensitively? How does that square with the code-point ranking?

A: They are two independent rules. Uniqueness is trimmed and case-insensitive: "Bo",
" bo " and "BO" name the same pupil, the second attempt is a 409, and what you typed
first is what is stored, byte for byte. Presentation and ranking use that stored raw
string compared by code point (Q5) — so uniqueness never makes the ordering
case-insensitive. A pupil stored as "ada" is the same pupil as "Ada" would be, yet in
the ranking it sorts below any name starting with an uppercase Latin letter up to 'Z'.
