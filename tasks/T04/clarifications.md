# T04 — clarifications (product-level)

The board's answers to the open product questions for "Uppföljning avgifter". These complement
`tasks/T04/spec.md` and change no functional requirement; where a clarification fixes a value,
the FR pins it.

## Fee due day (due_day) default

Default due day is the **26th** of each month — the association's standing practice for the
avgift invoice date. A run of `POST /api/fees/generate` may carry a different day (1–31) for the
months it creates; there is no retroactive edit. If the chosen day does not exist in the month,
the due date falls on the last day of that month (a 31st due day means 29:e februari in
2028-02). Being late is judged only strictly AFTER the due date: a payment landing ON the 26th
is never förfallen.

## Fee rate default and where the amount comes from

The monthly amount per unit is its area times the association's fee rate `pris_per_m2`. The
default rate is **43.00 kr/m²** — the most recently bokfört level (2025). When the board raises
the fee, it passes the new rate in the SAME month's routine: the same number to the bulk booking
in Ekonomi and to the generate action. Amounts are frozen per record when generated, so a later
rate change never rewrites history. A rate-history editor is deliberately out for this round.

## Rounding

Amounts are rounded to two decimals using the app's existing money rounding — the identical
Python rounding the bulk avgift booking already applies. Consequence the board accepts: when the
same rate is used for generating and for the bulk booking, every expected amount matches its
booked belopp exactly. Totals in the view sum the stored per-record amounts; they are never
re-rounded. The API returns plain numbers; only the display formats them.

## Pre-generation month view behavior

Opening a month that has no generated schedule shows the Swedish placeholder `Inga avgifter har
genererats för denna månad.` with a single primary action `Generera avgifter`. Browsing a month
never creates data by itself — the board member creates the schedule consciously, one click
away. This applies to every month from the feature start forward; the older months (2023–2025)
are not part of the follow-up view at all and cannot be navigated to.

## Feature start month

Follow-up covers **2026-01 forward**. The years 2023–2025 exist only as bokföring and
årsredovisning, where the follow-up view has nothing to reconcile against per unit; making them
navigable would tempt the board into "generating" schedules whose frozen amounts use today's
rate against last year's bookföring. The view therefore cannot navigate before januari 2026.

## Currency format

All amounts are SEK. The API returns plain JSON numbers (two-decimal precision, no thousands
separators, no currency suffix). The view formats money with the app's existing sv-SE helpers:
whole-kronor display in the list and totals (`47 120 kr`), two-decimal display where a rate or
fraction matters (`43,50 kr`) — the same helpers every other view already uses, so formatting
stays uniform across the administration.

## Status wording in the UI

The interface language stays Swedish, consistent with the rest of the app. The list labels are
`Betald`, `Förfallen` and `Saknar` as chips; `Förfallen` rows carry the extra visual highlight so
the overdue block reads first. The API values remain the exact lowercase words
`betald`/`förfallen`/`saknar`. No English fallback strings exist anywhere in the product.

## What counts as "paid" through the existing booking flow

A unit's month counts as betald on its own whenever the books contain an avgift inflow for that
unit in that month — which is exactly what "Boka avgifter" in Ekonomi produces. The manual
`Markera betald` button is the exception path: money received but not yet bokfört (swish to the
bankgiro the kassör has not reconciled, cash, an old autogiro drag). It records the follow-up
status only; the money itself must still be bokfört through the ordinary routes when the
reconciliation happens. That is the whole no-double-counting rule in product words: the books
are the only place money lives, and Uppföljning is a lens on them, never a second source that
creates income.
