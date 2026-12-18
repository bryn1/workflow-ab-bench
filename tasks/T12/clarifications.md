# T12 — Clarifications (product-level answers)

The board's answers to the open product questions for "Försäkring och skador". These
complement `spec.md` and change no functional requirement; where a clarification fixes a
value, the FR pins it. Ambiguous seeds from the intent brief are answered with the board's
explicit reading (Q1–Q8 below); nothing here is left coin-toss.

## Q1 — May two policies overlap in time? (Overlap of POLICIES with each other)

Yes — deliberately allowed. An association renewing late, running an old and a new home
insurance for a few weeks, or carrying a separate bostadsrätts-/hyresgästpolicy alongside the
fastighetsförsäkring is normal life, not bad data. There is no "one policy at a time"
constraint and no validation against other rows' periods. Consequence the board accepts:
the year statistic sums them ALL in full — in 2025 the spec's policies A and C overlap
juni–augusti and both count (340 000 öre, not 250 000). Uniqueness exists ONLY for
`polisnummer` (Q2).

## Q2 — What makes a policy a duplicate?

The `polisnummer` alone, case-sensitive, against rows currently in the database: a second
POST/PUT carrying it → 409 `"polisnummer <value> finns redan"` — the same UNIQUE-collision
discipline the app already applies to a unit's `beteckning`. Two DIFFERENT bolag may not
share a polisnummer either (the number is the key the bolag itself quotes in every
ärendekontakt). Deleting a policy frees its number for reuse (the registry is a live list,
not an immutable ledger).

## Q3 — Which date-validation rule do `start`/`slut`/`anmald` mirror?

The app's EXISTING strict ISO check: exact shape `YYYY-MM-DD` AND a real calendar date
(`2025-13-01`, `2025-02-30` fail; the same rule the CSV import and transaction CRUD use).
The brief said "check domain.py" — verified at HEAD `9a9402f` the helper (`is_valid_iso_date`)
actually lives in `app/r_tx.py`, imported by `app/r_import.py`; domain.py holds none. What
must mirror is the SEMANTICS, and the spec pins them (P-2). One field-name consequence the
board fixes here: the new endpoints answer 404 `"enheten finns inte"` / `"policyn finns
inte"` for unknown references — NOT the old transactions create-time 400
`"enhets-id finns inte"` (that stays where it lives, PASS_TO_PASS-frozen). 404 because for
a NEW feature the reference itself is the missing resource; 422 is for wrong SHAPE, 404 for
a shape-valid id that names nothing.

## Q4 — Cross-field money rules (utbetalning > premie, självrisk vs utbetalning)?

None exist, explicitly. A payout may exceed the monthly premium a thousandfold (that is what
a vattenskada does), a payout may sit below the självrisk, either may be 0, either may be
null while the claim is young. Validating "does the payout make sense" is the bolag's job,
not the log's; the app records what the board knows. The ONLY money rules pinned are the
mechanical ones: integer-valued öre, no negative values, and `premie_manad_ore > 0` (a
policy with zero premium is not a policy, it is a filing error).

## Q5 — What does the statistics endpoint answer for a year with no data?

`200` with zeros — `{"ar": Y, "antal_skador": 0, "summa_utbetalning_ore": 0,
"premie_ore": 0}` — the same "an empty year is a state, not an error" posture the year views
already use. An empty year is what the board wants to SEE (försäkringsåret 2027: noll skador
so far). Only genuinely impossible requests fail: year outside 1900–2999 → 404 `"okänt år"`,
non-integer year string → the framework's 422. The endpoint never consults the clock: the
year is the explicit path parameter and the answer is a pure function of the stored rows
(as_of-free by construction).

## Q6 — "Closing a policy that overlaps nothing" — is that a 409?

No — and this answers the intent seed's open question with the board's reading: there is NO
separate close-operation and NO overlap-based rejection anywhere. A policy's period is just
its `start`/`slut`; editing `slut` earlier is always legal (moving `slut` before `start` is
the shape error 422 `"slut måste vara senare än eller samma dag som start"`, same-day is
fine), and a policy that happens to cover zero months of a given year simply contributes
0 öre to that year's `premie_ore`. Overlap only ever MEASURES; it never blocks a write. (The
only policy 409s that exist: duplicate `polisnummer`, and deletion while skador reference it
— Q7.)

## Q7 — Deleting a policy that skador reference — cascade or refuse?

Refuse: `409 "policyn refereras av skador"`, no cascade. The 409s in this app's data model
so far are exactly this kind of referential guard (a unit referenced by rights/transactions
cannot be deleted), and silently deleting the policy under an open claim would erase the
answer to "which bolag do we chase?". The operator path is: delete or re-point the skador
first, then the policy. By the same pinned reading, a SKADA whose `unit_id` dangles (unit
deleted — the units 409-check deliberately does not learn about skador, keeping the existing
contract byte-identical) survives with `—` in the UI; statistics keep counting it, because
the report happened in that year regardless.

## Q8 — Why öre integers instead of the app's REAL kr?

Because the premium totals in this ticket are pure integer arithmetic: `premie_ore = Σ
premie × månader` and `Σ utbetalning_ore` never touch a float, so the year statistics can be
asserted byte-exactly with zero rounding tolerance (T04's amendment A-8 float-noise problem
is structurally impossible here). The API stores and answers integers (JSON ints); the
display divides by 100 and formats with the existing sv-SE helpers, so the user never sees
öre. This convention is scoped to T12's new fields only — the `transactions` kr REAL world is
untouched (P-9), and the board accepts the two-conventions-in-one-DB consequence.

## What "year" a number belongs to (attribution rules in one place)

A skada belongs to the year its `anmald` date falls in — the year the phone rang, not the
year the money arrived or the claim closed (there is no closing date in this model). A
premium month belongs to a year when the policy period touches that calendar month at all —
see the spec's FR-7 rule and FR-8 hand-trace (`2025-03-15..2026-09-30` = 10 months in 2025,
9 months in 2026: januari–september, October already uncovered). Partial months are
counted whole, never prorated by days: an insurance premium is billed per started month,
which is exactly how the bolag's own avi works — the same convention as the association's
own avgift booking (`datum = YYYY-MM-01`).

## Status wording in the UI

The interface language stays Swedish like the rest of the app. API values are the exact
lowercase words `inrapporterad` / `bedömd` / `avslutad`; the chips show `Inrapporterad` /
`Bedömd` / `Avslutad`. The machine moves one step forward only — a claim that skips bedömning
straight to avslutad is exactly the audit trail the board does NOT want — and an `avslutad`
row is write-locked (edits 409) with deletion left available as the correction door. No
English strings exist anywhere in the product.

## Insurance money and the bokföring (no-double-counting corollary)

The log never writes `transactions`. When the bolag's ersättning actually lands on the bank
account, it is bokfört through the existing Ekonomi routes (or CSV import) like any other
inflow; the `utbetalning_ore` on the skada is the follow-up record, never a second source of
income. Same discipline the fee-follow-up layer (T04) established: the books are the only
place money lives.
