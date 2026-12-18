# T10 — clarifications (product-level)

The board's answers to the open product questions for "Parkeringsplatser och kö". These
complement `tasks/T10/spec.md` and change no functional requirement; where a clarification
fixes a value, the FR pins it.

## Duplicate place number

A place number identifies the place itself — two places cannot share one, and the API does
not guess. A second `POST` with an existing `nummer` is **409** `"nummer … finns redan"`,
the exact idiom the lägenhetsregister already uses for duplicate beteckning. Numbers are
compared byte-exact (no case folding): `"P1"` and `"p1"` are two different garage doors
until the board renames one.

## Money is integer öre

The register's `manadsavgift_ore` is a whole number of öre, never a float. A monthly fee of
250:50 is `25050`. This is deliberate: the register is a price list that gets summed for
reports, and integer öre sum exactly — no binary-float drift, no re-rounding arguments at
the year-end meeting. (The bokföring keeps its existing REAL-kr columns untouched; T10
never touches them.) The API only ever speaks `manadsavgift_ore`; the view converts for
display with the existing two-decimal helper (`250,50 kr`).

## Joining twice for the same yta

**409, never a silent 200.** A second uppregistering for the same unit and same yta-typ
(`ko`, `erbjuden` or `kopplad`) returns `"enheten finns redan i kön för den ytan"`. A
double-clicked form must not be able to give a hushåll two queue seats, and a "successful"
second join would tell the board the household is waiting twice. If the household's contact
or date is wrong, the board removes the row (`Lämna kön`) and re-joins — the new row then
sits at the tail, which is honest: the kö position is the registration history itself.
Joining for the OTHER yta-typ is always legal: one bil-plats and one mc-plats per unit.

## Unit deleted while in kö — what happens to the row (pinned)

The queue row **survives** the unit deletion. There is deliberately no foreign key from the
queue to `units` and no cascade: the existing "delete lägenhet" rule (409 only when
rights/transactions reference the unit) stays byte-identical and must never start 409:ing
or 500:ing because of parking rows. The surviving row reads in `GET …/ko` with
`beteckning: null`, still counts in `antal_i_ko`, and can even be offered a place (the
board sees the null designation and handles it). The honest path is `Lämna kön` first; the
surviving row is the safety net that keeps the API total — no operation on a deleted unit
can crash the register.

## Place deleted while kopplad — frees the unit (pinned)

Yes: **deleting the place frees the household back into the kö.** The place row goes; the
queue row survives with `status "ko"` and `plats_id` null, keeping its original
`anmald_datum` and id — so the unit re-enters the queue exactly where it historically
belongs. The kö belongs to the households, not to the asphalt: a demolished garage bay
must not silently erase anyone's waiting time. The inverse direction is FR-5: removing the
queue row (`Lämna kön`) makes the place `ledig` again.

## What "tacka nej" means (rotation semantics)

Declining an offer = **no longer waiting for that yta**: the declining row is deleted and
the same place is immediately re-offered to the next waiting unit, server-side, inside the
same call (`rotated_till` in the response; `null` when the kö runs out, and then the place
is simply ledig again). The rejected alternative was rotating the decliner to the kö tail:
it would need a mutable position column beside `(anmald_datum, id)`, and two orderings that
can disagree is exactly the kind of ambiguity the register must not have. If a household
changes its mind after declining, it registers again and takes a new tail position.

## Why an `as_of` parameter on statistics

So "läget per den 28:e" is a first-class board question and the sealed tests are
deterministic without clock patching — the same hook the avgiftsuppföljning uses. Waiting
days are plain whole-day ISO differences against `as_of`; rows registered after `as_of`
simply did not exist in the kö that day. Beläggning always reads the current register
(places have no history), only the kö side is date-filtered. Without `as_of` the endpoint
defaults to today's date; no acceptance leg pins that default's value.

## Empty kö and empty register

Both are a state of the association, not an error. `GET …/statistik` on an empty register
returns 200 with the fixed zero-shape — both yta-typers always present, counts `0`,
`belaggning_pct` and `vantetid_dagar_medel` `0.0` (never null, never a division-by-zero
error, never a 404). An empty month of a staircase is still a staircase; so is an empty
kö with zero places.

## Status words

The API speaks the exact lowercase words `ko`, `erbjuden`, `kopplad` (place view derives
`ledig` from "no row references the place"). The SPA chips capitalise them for reading:
`Ledig`, `Erbjuden`, `Kopplad`, and `I kö` for a plain queue row. The two yta values are
`bil` and `mc` — the association's own words, used identically in API, storage and UI
(select options `Bil`/`Mc`). All error details are Swedish; no English fallback strings
exist anywhere in the product.

## One place per yta, offers one at a time

A unit holds at most one queue seat — and therefore at most one place — per yta-typ; bil
and mc are independent ledgers. A place is offered to exactly one household at a time
(`"platsen är inte ledig"` guards the second offer), but several places may run offers in
parallel down the same kö: two garages emptied the same week produce two offers to the
first two waiting units, each rotating independently.
