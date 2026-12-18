# T13 — clarifications (product-level)

The board's answers to the open product questions for "Laddstolpar". These complement
`corpus-draft/T13/spec.md` and change no functional requirement; where a clarification fixes
a value, the FR pins it.

## Pris-konfigurationen: form, giltighet, varför sträng

The price nyckeltal is a **string** with exactly two decimals (`"2.50"`, pattern
`^[0-9]+\.[0-9]{2}$`) and must be **strictly positive**. The string form keeps the number
byte-exact through JSON (the same discipline the kWh values use); a JSON number would let
`2.5` vs `2.50` become two spellings of one stycketal. `0.00` is deliberately rejected: a
zero price would silently zero every Kostnad column and make the monthly underlag lie
about förbrukningen — "fri laddning" is a bokföringsbeslut the board makes outside this
register, not a nyckeltal value. Default `"2.50"` kr/kWh (a plain-nivå elavtalsvärde 2026);
the board changes it with one POST, there is no rate history — the register prices
everything at the CURRENT rate, and the board is responsible for POSTing the new rate the
day it takes effect. That is the whole model: one number, one source of truth.

## Är forbrugt_kwh = 0 tillåten?

**Yes.** `"0.00"` is a legal session (kostnad 0.00): a plugged-in session that drew nothing
is a real fact worth registering (the board wants the count, not just the sum). Forbidding
zero would tempt the registrant to fudge `0.01` and poison the sums. Negative kWh is
impossible by the shape rule (no sign exists in the pattern), so a meter read-backwards is
a shape error (422), never a negative number in the register.

## Anslutande sessioner: start == en annans slut

Sessions on the same stolpe are **half-open intervals** `[start, slut)`: a new session
starting at exactly the minute another ended is legal (201) — handing the same stolpe
straight over at 20:00 is normal garage life, and a rule that rejected it would force
one-minute gaps into real meter readings. Anything actually overlapping the stored
interval is a double-booking of one physical post and is refused 409 with zero side
effects. The boundary is stated so the behavior at the seam is pinned, not a coin toss.

## Okänd enhet: varför 404 och inte 400/422

Shape errors (missing key, non-integer, malformed string) are 422 — the request was
ill-formed. A well-formed request naming an `enhet_id` the association does not have fails
on a MISSING REFERENT, which in this app is 404 with `{"detail": "enheten finns inte"}` —
the same idiom the T03 reconciliation link established, so the SPA's error banner reads
identically wherever the board meets it. (The existing transactions POST keeps its own
older 400 wording — untouched, Non-goals; T13 never edits existing contracts.)

## Månadsregex: varför speglad byte-exact från r_tx.py, men striktare än tx-filtret

`statistik?manad=` accepts ONLY `^\d{4}-(0[1-9]|1[0-2])$` — the app's existing strict month
idiom, taken verbatim from `_MANAD_YM_RE` / `BulkIn.pattern` in `app/r_tx.py`. The bare
month number 1–12 that the transactions filter also accepts is deliberately NOT accepted
here: there the leniency means "this month in every year" (a browsing filter), while a
statistics call is one specific invoice period — a bare `6` would be ambiguous and could
look like a legitimate zero month. T03 froze this exact seam as its amendment lesson:
where a spec touches an existing validation idiom, the spec mirrors the regex byte-exact
and pins the contrast, so a one-shot implementer invents nothing.

## Tom månad: nollor, inte fel

A valid month with zero sessions answers 200 with `enheter: []` and totalt-zeros. The
statistics view is a debit-underlag: "0 sessioner, 0.00 kr" is a confident statement the
board can sign, where an error would make an empty month indistinguishable from a typo.
The error case is reserved for malformed input (422) — the same posture T03 took for the
empty reconciliation month, with the roster-exclusion twist: statistik lists only units
that actually charged, so the empty case is an empty list, not 36 zero rows.

## Radering är alltid tillåten — aggregationen sker vid läsning

`DELETE /api/laddning/sessions/{id}` is 204 for ANY stored session, whatever its dates:
nothing is ever materialized or frozen. Statistik, session lists and every kostnad is
recomputed from the current rows and the current price on every GET, so a deleted session
leaves nothing stale behind in any month, past or future. A "delete only before the
month closes" rule would invent a bookkeeping state this register deliberately does not
have; the board's correction path is delete-and-repost, full stop.

## Avrundning: halvt-till-jämnt (Python round), samma pengavrundning som bokföringen redan använder

Per-session cost = `round(kWh × pris, 2)` with Python's built-in round — half-to-even
(banker's rounding) to the öre — which is literally the same rounding the existing
bulk-avgift booking applies (`round(areal × pris, 2)`), so the register and the books can
never disagree about how a tie resolves. Exact ties are not hypothetical here: dyadic
values like kWh 1.25 at pris 2.50 produce the tie 3.125 exactly, and the spec pins
3.12 (down, since 12 is even) with 1.88 (up, since 18 is the even side of 1.875) —
a half-up implementation fails the worked example. Group totals are plain sums of the
already-rounded session costs with one outer noise-strip round; they are never re-rounded
into different numbers, matching the T04 "totals are exact sums" doctrine.

## Vilken månad en session tillhör: startmånaden

A session counts in the calendar month of its `start` — including one that starts 2026-01-31
and ends 2026-02-01 (January only). The start is when the laddning happened for
debitering purposes; a slut-based or split rule would either move a whole session to a
month the car barely touched it or invent proration the meters never provide. Dates and
times are naive local wall-clock strings with no timezone anywhere — exactly the plain-date
discipline the rest of the app already runs on; a session's period is compared as written.

## Laddning bokförs aldrig — registret är ett underlag, inte ett flöde

No laddning call ever writes a transaction: the electricity the board pays for is bokförd
when the faktura arrives (existing Ekonomi flows), and debiting the boende is a separate
manual decision the statistik only supports. If the register auto-booked, the same money
would risk entering the books twice (once per session, once per faktura) and the T04
no-double-counting doctrine — the books are the only place money lives — would be broken.
Hence the zero-transaction guard is a binding FR, not a style note: after any laddning
scenario the transactions and redovisning reads are byte-identical.
