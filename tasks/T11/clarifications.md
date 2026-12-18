# T11 — clarifications (product-level)

The board's answers to the open product questions for "Ärenden". These complement
`spec.md` (same directory) and change no functional requirement; where a clarification fixes
a value, the FR already pins it. Question numbers are the ones `spec.md` cites.

## Q1 — May two ärenden have the same rubrik?

Yes — duplicates are legal, in rubrik and in every other field too. Nothing in this app has
ever been unique except a unit's beteckning, and the feature's identity rule is the id. Two
members reporting the same leak is two cases with (possibly) different ansvarig, prioritet
and förfallodatum, each running its own status path; silently swallowing the second report
would lose the fact that a second person reported it. The list view finds cases by id, and
the acceptance table pins double-creation twice with identical fields.

## Q2 — What exactly is an "ansvarig", and what happens when that member is renamed?

`ansvarig` is a member's full name — `fornamn`, one space, `efternamn` (e.g.
`"Anna Lindqvist"`) — and it must name an existing member at write time, else 404. The
match contract is the app's ONE existing by-name idiom, the CSV import's enhet/beteckning
lookup in `app/r_import.py`: value `.strip()`ed, compared EXACT and case-sensitive. The
existing code resolves references BY NAME AT THE EDGE and freezes what the write resolved
(an imported row keeps the unit it got at import time; nothing in the app rewrites stored
rows when an upstream record changes, and T11 does not invent such a mechanism). So the
ärende keeps the name string exactly as it was accepted: a later rename of the member never
rewrites old ärenden, filtering by the new name does not find them, and — since T11 ships no
edit route — the name stays as recorded. The board accepts this because an ärende is a
follow-up note, not a legal register: a re-assignment is made by closing the stale case and
opening a fresh one. The same rule covers `enhet`: the beteckning is frozen at write time;
renaming or re-designating a unit never rewrites old cases.

## Q3 — What does an empty transitions list look like?

`"transitions": []` — the key is ALWAYS present in every ärende detail object (the 201 from
creation, the 200 from GET detail, the 200 from a status transition), as an empty JSON array,
never null and never missing: an empty history is a fact ("nothing has moved yet"), while
null would read as "unknown". Collection rows (`GET /api/arenden`, `…/förfallna`) carry
exactly the nine table columns and NO transitions key at all — the list is the app's light
`SELECT *` passthrough idiom (like `GET /api/transactions`), and history belongs to the
detail view. A consumer that needs the log reads the detail; the absence in the list is
shape economy, not missing information.

## Q4 — Why does an unknown status/typ in a FILTER answer 400, when other bad input is 422?

Two different mistakes. A filter's `status`/`typ` value is a claim about the product's
closed enum — the client used a word the product does not have — and that is answered where
the app already answers "the submitted value is not one of ours": a 4xx with a short Swedish
reason (`"okänt status"`, `"okänd typ"`, mirroring the import's `"okänd kategori"`). The
brief pins 400 for these; it is a deliberate, recorded choice. Request-BODY shape (a missing
field, a Literal violation, `rubrik: ""`) is answered by the framework's 422 exactly as the
app already answers e.g. `belopp <= 0` today — T11 keeps both lanes untouched. The existing
`manad` filter stays 422 because a bare `"2026-13"` is a FORMAT (shape) mistake, not an
enum-membership one. Consequence the same logic pins: a malformed BODY answers 422 even when
the id in the path does not exist — the framework validates the body before the handler can
look the id up, and the suite must not read that as a missing 404.

## Q5 — Why is skipping a status legal (strictly forward) instead of a step-only chain?

The rule the board wants enforced is the DIRECTION, not the ceremony: nothing ever moves
backwards, and `avslutad` is terminal. A squirrel-cage chain (only adjacent steps) would
force the board to click `under-arbete` on a tap that was fixed in ten minutes — inventing a
transition that never happened, logged as if it had, purely to satisfy the machine. That is
worse audit data than an honest skip. The transition log therefore records the path ACTUALLY
taken (`öppen → åtgärdat → avslutad` is a complete, truthful history), and the pinned table
in FR-8 is the whole legal set — six arrows; everything else (backwards, same-status,
anything out of `avslutad`) is the one 409 string. Same-status is refused because a no-op
"update" would fake a touch event and double-log a move that did not happen.

## Q6 — Is an ärende förfallen ON its förfallodatum?

No — strictly AFTER, never on the day itself. `as_of` equal to `forefallodatum` does not
include the case; the next ISO day does. This is the app's own date discipline end to end:
dates are plain ISO strings compared as-is, with no clock or time-zone conversion anywhere
(`app/domain.py` compares date strings lexicographically, e.g. the `UTSLINGAR_ARETS_SLUT`
rule), and the association's standing due-date ruling is that being late begins the day
after the due day. A case due 2026-02-10 is worked on during 2026-02-10 without being
called overdue; `GET /api/arenden/förfallna?as_of=2026-02-11` shows it.

## Q7 — Why don't avslutade ärenden ever appear as förfallna?

The förfallna view is a to-do list — "what is overdue and still waiting for us?" A closed
case waits for nothing, even if it closed after its date. Lateness of finished work stays
visible where it belongs: the detail's transition log shows exactly when (and to what) it
moved. Including avslutad rows would make the count of "förfallna" a mixture of open work
and history, which is the number the board must be able to trust at a glance.

## Q8 — Who or what is the "av" of a transition?

Whoever the registrerande says did the move, as a free-text name: the association has ONE
shared door key and no user accounts (the door-gate's pinned LIMITATION), and the people who
actually do the work are often not members of the board at all — the fastighets-skötare, an
external firm, a building representative. A membership check on `av` would exclude exactly
the people most often performing the work, so it is deliberately absent (unlike `ansvarig`,
which is a board-side assignment and IS membership-checked at write time). The string is
required non-empty and stored byte-verbatim, with no folding or trimming beyond JSON —
`"Styrelsen"` is a perfectly good entry.

## Q9 — Why is the transition log's datum the server's date, with no as_of-style override?

The log is the audit record of when each move actually happened; letting the client date its
own history would make the machine's whole point (a trail that cannot be quietly rewritten)
false. The as_of hook exists precisely where a READ needs a query date (the förfallna
derivation, like the fee follow-up's as_of before it) — never for records. Tests read the
same clock the server writes: `datetime.date.today().isoformat()`.
