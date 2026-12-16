# T03 — Clarifications (product-level answers)

## Q1 — Why is the amount tolerance exactly ±1.00 kr?

Because fee amounts are two-decimal numbers and bank transfers arrive with rounding or
a small bank fee deducted, while two different units' fees never come closer than
about 40 kr apart (the smallest area step in the roster is 1 m² at roughly 40 kr/m² per
month). ±1.00 kr therefore forgives real-world bank rounding without ever making two
units' fees ambiguous, and the 1.00-exactly boundary is stated in the spec so behavior
at the edge is predictable, not a coin toss.

## Q2 — What exactly counts as a description token, and why surnames?

Bank description text is free-form and what the property manager types varies, so the
rule accepts the two tokens a treasurer actually writes: the unit designation ("1/1")
or the surname of the member who currently holds the right to the unit (the person who
actually pays). Matching ignores case including Swedish å/ä/ö, and the designation may
not sit next to a digit — otherwise "1/1" would false-fire inside "11/1" or "1/12".
When rights change hands, the new holder's surname is the live token; a payment citing
the previous owner is a case the board links manually.

## Q3 — What happens with a partial payment?

It is never an automatic match: money below the expected amount (beyond the ±1.00 kr
tolerance) must not silently mark a member as paid — the association's records must not
say a fee is covered when it is not. The deposit stays visible under "Inbetalningar
utan koppling" so the board decides: link it manually (their judgment outranks the
amount, and the row then reads Matchad with source "Manuell"), or correct the row
under Ekonomi. No installment model is introduced.

## Q4 — Who may unlink a match, and why can't automatic matches be unlinked?

Manual links are the board's judgment, so the board can always remove them (204).
Automatic links are the deterministic rule itself: an "unlink" button that the rule
would immediately re-create on the next look is dishonest UI. The honest correction
path is what actually changes the outcome — edit or delete the deposit through the
existing Ekonomi editor, which the spec's FR-8 message says in Swedish.

## Q5 — What does "monthly" mean, time-zone-wise?

The calendar month of the transaction's ISO date (its YYYY-MM prefix), exactly the
convention every existing month filter in the app already uses. Dates in this app are
plain ISO date strings and no clock or time-zone conversion happens anywhere: a payment
dated 2024-06-30 belongs to June regardless of when it was uploaded or viewed.

## Q6 — What separates an expected fee from a bank deposit?

The unit stamp, which already exists in the data: a fee the board booked carries the
unit (created via the bulk-avgift booking or the seed) and IS the expected income; an
imported avgift inflow without a unit is what arrived in the bank. Practically: the
bank listing should be uploaded without the unit column filled in, so payments stay
visible as deposits for the matching to place; a row imported with a unit already
resolved counts as booked income, not a deposit.

## Q7 — Why does a manual link require the month's fee to be booked first?

So the books stay honest and the view answers one question: "did this unit's booked fee
arrive?". If a payment shows up for a month the board has not booked yet, the correct
order is: book the fee (the existing bulk-avgift action), then link. Letting links
point at non-existent bookings would create phantom "expected income" the ledger never
recorded, and would make the amounts in the view disagree with the accounting views.

## Q8 — Why is an empty month a 200 with a full roster, not an error?

So the treasurer always sees the whole staircase: 36 units, all "Ej matchad", before
anything is booked — an empty month is a state of the association, not a mistake. A
malformed month (not YYYY-MM, or a bare month number) is the 422 instead, mirroring the
strict month discipline the transaction filters already use, so a typo can never look
like "nobody has paid".
