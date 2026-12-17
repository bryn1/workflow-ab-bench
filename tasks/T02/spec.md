# Task T02 — Grill schemaläggaren (household chore rotation planner with fair-scheduling API)

Greenfield task. The implementer builds this service from scratch: stdlib-only Python
HTTP (no third-party packages) with SQLite for persistence. The service reads the
`PORT` environment variable (default 8000). All behaviour below is deterministic and
machine-assertable — no wall-clock reads, no randomness, no human judgment.

## User story

We are the household "Grill" — a shared flat where the same argument repeats every
Monday: who takes out the trash, who runs the dishwasher, and who feels they always
do more. Currently we negotiate by memory and mood, and whoever complains least ends
up doing the most.

As a member of household Grill, I want to keep a list of housemates and a list of
chores with an importance weight and a how-often interval, and have the planner hand
me the rota for a given ISO week. The rota must give the member who is behind the
next chore, the heavy chores must land where the load is lightest, and the whole
result must be the same every time for the same inputs. When somebody moves out
mid-rotation, the rota must reshuffle honestly, the history of who did what must
survive, and a fairness report must show — as plain arithmetic — how far each of us
sits from the group mean. The service speaks Swedish to the household
(user-facing copy: "Grill schemaläggaren"); the API contract below is what gets built.

## Functional requirements

FR-1: The service binds the TCP port from the `PORT` environment variable and falls back to 8000 when `PORT` is unset.
FR-2: Every non-empty response has `Content-Type: application/json`; DELETE success is 204 with no body.
FR-3: POST /api/members with JSON body {"name": <non-empty string>} creates a member and returns 201 with {"id": <server-assigned positive integer>, "name": <as given>}.
FR-4: GET /api/members returns 200 with a JSON array of every current member as {"id","name"} in ascending id order, and [] before any member exists.
FR-5: POST /api/members with a name equal to an existing member's name (case-insensitive, after trimming surrounding whitespace) returns 409 and creates nothing.
FR-6: POST /api/members with a missing, empty, whitespace-only or non-string name returns 400 and creates nothing.
FR-7: DELETE /api/members/<id> on an existing member returns 204 when at least two members exist, and the member no longer appears in GET /api/members.
FR-8: DELETE /api/members/<id> returns 409 when that member is the last remaining member, and the member remains listed.
FR-9: DELETE /api/members/<id> returns 404 when no member with that id exists.
FR-10: POST /api/chores with {"name": <non-empty string>, "weight": <integer 1..5>, "days_between": <integer >= 1>} creates a chore and returns 201 with a server-assigned id.
FR-11: POST /api/chores returns 400 and creates nothing when weight is missing, non-integer or outside 1..5, or when days_between is missing, non-integer or below 1.
FR-12: POST /api/chores returns 409 and creates nothing when the chore name duplicates an existing chore (case-insensitive, trimmed, same rule as FR-5).
FR-13: GET /api/chores returns 200 with a JSON array of every chore as {"id","name","weight","days_between"} in ascending id order, and [] before any chore exists.
FR-14: A week string must match ^\d{4}-W(0[1-9]|[1-4][0-9]|5[0-3])$ and name a real ISO 8601 week; "2026-W53" is valid (2026 has 53 ISO weeks) and "2025-W53" is not (2025 has 52); any other shape is rejected with 400.
FR-15: POST /api/assign?week=<W> with a valid week returns 200 with {"week": <W>, "entries": [{"chore_id","chore_name","weight","member","done"}...]} ordered by ascending chore_id, and GET /api/assignments/<W> then returns the identical body.
FR-16: Due rule — a chore appears in week W's schedule iff it has no done record at all, or weeks_since >= interval_weeks, where interval_weeks = ceil(days_between / 7) and weeks_since = floor((Monday(W) minus Monday(L), in days) / 7) with L = the latest week in which that chore was marked done.
FR-17: Assignment order — the due chores are processed one at a time in order of descending weight, then ascending chore name.
FR-18: Pick rule — each processed chore goes to the current member with the smallest projected load, where projected load = sum of that member's done weights (all history) + weights preserved in W's done entries + weights already assigned to that member in the same pass; ties break to the alphabetically first member name; with zero members the result is 200 with "entries": [].
FR-19: Re-assign rule — POST /api/assign?week=W always recomputes from current state: entries with done=true are preserved exactly, every other chore that is due (per FR-16, excluding chores already done in W) is re-picked per FR-17 and FR-18; with no member or chore changes since the last assign of W, the chore-to-member pairings are reproduced exactly, entry by entry.
FR-20: GET /api/assignments/<week> returns 200 for a week that has been assigned and 404 for a week that has never been assigned.
FR-21: POST /api/assignments/<week>/done/<chore_id> marks the entry's done flag true, returns 200, and the change is visible in GET /api/assignments/<week> and in GET /api/fairness.
FR-22: POST /api/assignments/<week>/done/<chore_id> returns 409 when the week was never assigned, when chore_id has no entry in that week's schedule, or when that entry is already done=true.
FR-23: A done mark in week L changes later weeks: a later POST /api/assign for any week W with weeks_since(W vs L) < ceil(days_between/7) omits that chore, and any week with weeks_since >= ceil(days_between/7) includes it again.
FR-24: GET /api/fairness returns 200 with {"members":[{"id","name","load","deviation"}...] in ascending id order, "mean", "spread"} where load = sum of that member's done weights over all assigned weeks, mean = load sum divided by the number of current members, deviation = load minus mean, and spread = max(deviation) minus min(deviation).
FR-25: GET /api/fairness with zero members returns {"members":[],"mean":null,"spread":null}.
FR-26: Deleting a member never rewrites any stored assignment entry: past and preserved entries keep the member name string, the deleted member disappears from GET /api/members and GET /api/fairness, and no later recompute assigns work to the deleted member's name.
FR-27: The service never reads the wall clock and uses no randomness: any sequence of API calls replayed against an identically seeded database produces byte-identical responses.
FR-28: State persists in a SQLite file whose path comes from the `CHORE_DB` environment variable (default `rotations.db`); deleting that file while the service is stopped yields a factory-empty service on next start.

## Non-goals

- No web UI, no HTML pages — JSON API only.
- No authentication, sessions or per-user visibility; one trusted household.
- No chore deletion and no chore or member editing; members are added and removed, chores are only added (history must stay append-only).
- No per-day scheduling, no time zones, no reminders or notifications.
- No multi-household support; one flat, one rota.
- No concurrent-write guarantees; the acceptance checks are strictly sequential.

## Acceptance surface

Service start (repo root): `CHORE_DB=<path> PORT=<port> python3 app.py` — stdlib-only,
no install step. Base URL `http://127.0.0.1:<port>`.

| Verb | Path | Request | Success | Failure |
|---|---|---|---|---|
| POST | /api/members | {"name": str} | 201 {"id","name"} | 400, 409 |
| GET | /api/members | — | 200 [{"id","name"}] | — |
| DELETE | /api/members/<id> | — | 204 | 404, 409 |
| POST | /api/chores | {"name","weight","days_between"} | 201 {"id","name","weight","days_between"} | 400, 409 |
| GET | /api/chores | — | 200 [{"id","name","weight","days_between"}] | — |
| POST | /api/assign?week=<W> | — | 200 {"week","entries"} | 400 |
| GET | /api/assignments/<W> | — | 200 {"week","entries"} | 400, 404 |
| POST | /api/assignments/<W>/done/<chore_id> | — | 200 {"week","chore_id","done":true} | 400, 409 |
| GET | /api/fairness | — | 200 {"members","mean","spread"} | — |

Entry object shape: {"chore_id": int, "chore_name": str, "weight": int, "member": str, "done": bool}.
`member` is the member NAME string (history survives deletion, FR-26).
Every 4xx response carries a JSON body; only the status code is asserted, not its text.
The full behaviour set FR-1..FR-28 is entirely new: every acceptance check
(P-1..P-n in the acceptance suite keyed to these FRs) is a new-behaviour check.

## Edge cases and error behavior

EB-1: Deleting the last remaining member returns 409 and the member list still contains that member (FR-8).
EB-2: Duplicate member name — same letters, different case or extra surrounding whitespace — returns 409 and GET /api/members is unchanged (FR-5).
EB-3: Invalid week strings — "2026-07", "2026-W5", "2026-W54", "2025-W53", "not-a-week" — return 400 from POST /api/assign, GET /api/assignments and the done route; a well-formed future week such as "2031-W01" is NOT an error and schedules normally (FR-14).
EB-4: weight 0, weight 6, weight "3" (string), missing days_between, days_between 0 — each returns 400 from POST /api/chores and GET /api/chores is unchanged (FR-11).
EB-5: Empty chore set (members exist, no chores): POST /api/assign returns 200 with "entries": [] (FR-15, FR-18); this is a valid empty schedule, not an error.
EB-6: Zero members with due chores: POST /api/assign returns 200 with "entries": [] (FR-18).
EB-7: Marking done on a week that was never assigned, on a chore absent from that week's entries, or a second time on an already-done entry — each returns 409 and flips nothing (FR-22).
EB-8: Mid-rotation member removal: after DELETE of a member that had pending (not done) entries, a re-POST /api/assign of that week re-picks those chores among the remaining members, while the done entries — including any of the deleted member — are preserved verbatim (FR-19, FR-26).
EB-9: GET /api/assignments/<valid-week> for a never-assigned week returns 404 (FR-20); DELETE /api/members/<unknown-id> returns 404 (FR-9).

## Definition of PASS_TO_PASS

| Set | Status | Basis |
|---|---|---|
| PASS_TO_PASS | N/A — greenfield row | This task builds a brand-new service in an empty repository; no prior implementation and no pre-existing test suite exist, so there is no earlier passing behaviour that could regress. Every check keyed to FR-1..FR-28 is a PASS_TO_NEW check; any regression rule for later tasks is defined against the state this task's suite freezes. |

## Data and seed hooks

Bootstrap (factory-empty service on a scratch port):

```bash
cd <repo root>
rm -f /tmp/t02-rota.db
CHORE_DB=/tmp/t02-rota.db PORT=8123 python3 app.py &
sleep 1
curl -s http://127.0.0.1:8123/api/members        # expect: []
curl -s http://127.0.0.1:8123/api/chores         # expect: []
```

Seed (exact order; ids are assigned 1,2,3... per resource in creation order):

```bash
BASE=http://127.0.0.1:8123
curl -s -X POST $BASE/api/members -H 'content-type: application/json' -d '{"name":"Alice"}'
curl -s -X POST $BASE/api/members -H 'content-type: application/json' -d '{"name":"Bo"}'
curl -s -X POST $BASE/api/chores  -H 'content-type: application/json' -d '{"name":"Diskmaskinen","weight":3,"days_between":7}'
curl -s -X POST $BASE/api/chores  -H 'content-type: application/json' -d '{"name":"Soptunnan","weight":5,"days_between":14}'
curl -s -X POST $BASE/api/chores  -H 'content-type: application/json' -d '{"name":"Dammsuga","weight":2,"days_between":21}'
```

Resulting state: members 1=Alice, 2=Bo; chores 1=Diskmaskinen (w3, d7),
2=Soptunnan (w5, d14), 3=Dammsuga (w2, d21).

Worked example (the deterministic arithmetic every fairness claim is checked against):

1. `curl -s -X POST "$BASE/api/assign?week=2026-W02"` → all three chores are due
   (never done). Process order by weight desc: Soptunnan(5), Diskmaskinen(3),
   Dammsuga(2). Soptunnan goes to Alice (0 vs 0, alphabetical tie), Diskmaskinen to
   Bo (0 < 5), Dammsuga to Bo (3 < 5). Expected entries in ascending chore_id:
   `{"chore_id":1,"chore_name":"Diskmaskinen","weight":3,"member":"Bo","done":false}`,
   `{"chore_id":2,"chore_name":"Soptunnan","weight":5,"member":"Alice","done":false}`,
   `{"chore_id":3,"chore_name":"Dammsuga","weight":2,"member":"Bo","done":false}`.
2. `curl -s -X POST "$BASE/api/assignments/2026-W02/done/1"` → 200.
   `curl -s $BASE/api/fairness` → Alice load 0 (deviation -1.5), Bo load 3
   (deviation 1.5), mean 1.5, spread 3.0.
3. `curl -s -X POST "$BASE/api/assign?week=2026-W03"` → all three chores are
   due: Diskmaskinen (last done W02, weeks_since 1 >= interval 1) and Soptunnan
   and Dammsuga, which have NO done record at all (FR-16 first branch; FROZEN
   Q5: a chore never completed before is always due). Expected entries in
   ascending chore_id:
   `{"chore_id":1,"chore_name":"Diskmaskinen","weight":3,"member":"Bo","done":false}`,
   `{"chore_id":2,"chore_name":"Soptunnan","weight":5,"member":"Alice","done":false}`,
   `{"chore_id":3,"chore_name":"Dammsuga","weight":2,"member":"Alice","done":false}`.
   <!-- Erratum 2026-12-17 (MC 13495), full derivation re-derived by hand and
   machine-confirmed: this step previously read "only Diskmaskinen is due (…
   Soptunnan interval 2 and Dammsuga interval 3 not yet elapsed)", which is
   arithmetically impossible under FR-16 — an interval gates only from L, the
   latest week the chore was marked DONE, and chores 2 and 3 have no done
   record at all (ASSIGNED in W02 is not done; Q5 confirms the first branch).
   Derivation: due set {Soptunnan(5), Diskmaskinen(3), Dammsuga(2)}; process
   order weight desc (FR-17) = Soptunnan, Diskmaskinen, Dammsuga; projected
   loads seeded from done history (FR-18, each done weight counted once):
   Alice 0, Bo 3 (Diskmaskinen W02). Soptunnan -> Alice (0 < 3), Alice -> 5;
   Diskmaskinen -> Bo (3 < 5), Bo -> 6; Dammsuga -> Alice (5 < 6), Alice -> 7.
   Entries ascending chore_id as listed. ISO Mondays 2026-01-05 (W02) and
   2026-01-12 (W03) give weeks_since = 1. -->
4. `curl -s -X POST "$BASE/api/assign?week=2026-W02"` again with unchanged members
   and chores returns the step-1 rota with the same chore-to-member pairings, the
   step-2 entry carried as done=true and everything else not done.

Reset: stop the service, `rm -f /tmp/t02-rota.db`, start again → factory-empty (FR-28).
