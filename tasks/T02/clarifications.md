# Clarifications — T02 Grill schemaläggaren

Status: FROZEN. These readings are part of the contract; the implementation must
follow them exactly. They resolve product questions only — how the service is built
internally stays the implementer's choice.

### Q1: What exactly counts as a member's "load" in the fairness report?

A: Load counts COMPLETED work only — the sum of the weights of chore entries the
member actually marked done, over all recorded weeks. Assigned-but-pending work does
not count toward the published totals. The scheduler internally looks ahead at
in-week assignments while building a rota, but that projection is never published;
the fairness report exposes only done loads, their mean across CURRENT members, and
each member's deviation from that mean.

### Q2: May work be marked done before the week (or the weekend) has actually passed?

A: Yes. The service does not observe the wall clock at all; it is a planning and
record-keeping service, not a reminder bell. A week's rota can be marked done immediately
after it is created. A done mark takes effect for later scheduling and for the
fairness totals from that moment on, and it never rewrites any other week's stored
rota. A second done mark on the same entry is refused, not silently accepted, so
double credit is impossible.

### Q3: When a housemate moves out, what happens to the history?

A: History is preserved. Past rota entries keep showing the departed member's name
as they were recorded — the record of who did what is never edited. The departed
member disappears from the member list and from the fairness report (fairness is
about the current household), and no future rota is ever assigned to that name.
Their already-done entries still stand as history.

### Q4: Which weeks exist, and how do weeks roll over?

A: A week is an ISO 8601 week date, "YYYY-Www". Weeks W01 through W53 are the
allowable numbering, but a week only exists if the ISO calendar really has it: 2026
has 53 ISO weeks, so 2026-W53 is valid; 2025 has 52, so 2025-W53 is rejected. A week
runs Monday to Sunday; intervals between weeks are counted Monday to Monday. There
are no time zones and no "current week": the caller always names the week, and any
valid week — past, present or far future — behaves identically.

### Q5: A chore says "every 3 days" in a weekly planner — what does that mean?

A: The planner works in whole weeks. The interval is rounded up to complete weeks:
ceil(days_between / 7). So 1 to 7 days means at least one full week between
completions, 8 to 14 means two, and so on. Each chore appears at most once per week's
rota. A chore never completed before is always due in the week you ask for.

### Q6: What happens if I ask for a week's rota twice, or the household changed since?

A: Asking again is always safe. With nothing changed, you get back exactly the same
rota, byte for byte. If the household changed since — a chore added, a member left,
work marked done — the service rebuilds the rota from the CURRENT state: everything
already marked done stays untouched, and the still-pending and newly-due chores are
re-shuffled among the current members. This is how a mid-rotation move-out is meant
to be absorbed: delete the member, ask for the week again, and their unfinished
chores are fairly re-picked for the remaining members.

### Q7: How aggressively does the rota push work onto the member who is behind?

A: Until the balance tips: each chore goes to whoever has the lowest running total
(completed history plus what the rota has already handed out in the same build), so
one member can legitimately receive several chores in one week while they are behind
— there is no cap per member per week. Ties at equal projected totals break
alphabetically by member name, and heavier chores are placed first so the hard work
drives the balance. Fairness here is arithmetic on weights, not vibes.

### Q8: What counts as the same name?

A: Names are unique in a case-insensitive way after trimming surrounding
whitespace: "Bo", "bo " and "BO" are the same housemate, and the second one is
refused. What you type is stored as given (first spelling wins). Chores follow the
same rule. The last remaining member can never be deleted — a household of zero is
not a household; emptying the flat means deleting members down to one and stopping.
