# T14 — Uthyrning av gemensamma utrymmen (common-space booking, half-open conflict rule)

Task spec for the BRF Syrsan admin app (FastAPI + stdlib sqlite3 backend in `app/`, vanilla
ES-module SPA in `web/`, pytest suite in `tests/`). Authored against the read-only clone at
HEAD `9a9402f`. This ticket EXTENDS the existing app; nothing that exists today is
re-specified. This file pins the product contract: API shapes, statuses, Swedish strings and
error behavior are binding; internal storage design is the builder's choice except where the
DDL below is explicitly pinned. Swedish strings are verbatim (byte-exact, UTF-8); everything
else is English. Length note: a task spec enumerates its whole acceptance contract, so it
exceeds the 150-line report norm. This document is SELF-CONTAINED: a coder who cannot read
the app finds every existing fact it relies on in §Context and §Pins on existing facts.

## §Context — what exists today (read-only surfaces T14 builds on)

The app is a single-port FastAPI service (`app/main.py`, entry `python app/server.py`,
`PORT` env, default 8651) serving `/api/*` JSON routers plus a static vanilla ES-module SPA
from `web/`. SQLite via stdlib `sqlite3`; the DB file is env `BOSTADSRATT_DB` (default
`bostadsratt.db` at repo root), auto-created and demo-seeded on first connect unless
`PUBLISH_MODE=1`. Errors raised by the app use FastAPI's shape `{"detail": <str>}`; the
existing endpoints keep that shape at 404/400/422 by raising `HTTPException` manually rather
than relying on pydantic auto-validation (whose default 422 body is `{"detail": [...]}` —
that default still applies to missing-required-key cases, and T14 matches existing endpoints
exactly there). Dates are plain ISO strings; no clock or time-zone conversion happens
anywhere. A dev-only `POST /api/seed/reset` wipes and re-seeds (403 only under
`PUBLISH_MODE=1`, which the sealed harness does not set). Every `/api/` response carries
`Cache-Control: no-store` from a middleware keyed on the path substring `/api/` — routes
added by T14 inherit it with zero work. The door-gate (`SYRSAN_DOOR_TOKEN`, cookie
`syrsan_door`) and, when the door is UNSET, the per-visitor `DemoWriteGuard`
(10 writes/300 s on mutating methods) wrap every route automatically; the new
`/api/uthyrning*` routes simply inherit both postures. The SPA nav is a hash router
(`web/js/router.js`, `ROUTES` array of `{hash, label, render}`; currently exactly seven tabs:
**Översikt, Lägenheter, Medlemmar, Ekonomi, Kalkyl, Granskning, Årsredovisning**); each view
is one ES module under `web/js/views/` exporting `render(el, params)`; a global year
parameter (`params.ar`, localStorage `brf.ar`, selector fed by `years.js` `yearsPresent()`)
reaches every view through `params`. Shared helpers live in `web/js/api.js` (`api(path)`
wrapper, throws `Error(detail)`, raw JSON never shown) and `web/js/ui.js` (`el`, `field`,
`formDataJson`, `openDrawer`, `toast`, `emptyState`, `skeletonList`, `monthLabel`, `fmtKr`,
`fmtKr2`, `fmtDate`). The existing app has NO notion of common spaces, rentals or bookings —
see §Absence-proof.

The T14 delta: a rental registry for the association's common spaces — rooms and their
bookings — with ONE pinned conflict rule (half-open interval overlap), a cancellation
history, a calendar query, a month-aggregation statistic, and one new SPA tab. No existing
endpoint, table, seed row or view changes.

## User story

Som ordförande i BRF Syrsan förvaltar jag föreningens gemensamma utrymmen — samlingslokalen,
gästparkeringen och groventréna — i appen i stället för i en papperslapp i TV-tvättstugan.
Jag registrerar varje utrymme (namn, typ, max antal deltagare) och bokar det åt en
kontaktperson med start- och sluttid till minuten. Systemet vägrar **dubbelbokning**: två
bekräftade bokningar på samma utrymme får aldrig överlappa, men en bokning som slutar
18:30 och nästa som börjar 18:30 är alltid okej. Avbokade bokningar förblir i listan som
historik men frigör sin tid. I en kalendervy ser jag tidslinjen och i en månadsstatistik
ser jag beläggningen per utrymme i timmar.

## Functional requirements

### FR-1 — Data model (DDL pinned; no seed rows; reset extended)

Two new tables, created idempotently at connect like the existing schema (`CREATE TABLE IF
NOT EXISTS`; `PRAGMA foreign_keys=ON` stays global):

```sql
CREATE TABLE IF NOT EXISTS utrymmen (
  id INTEGER PRIMARY KEY, namn TEXT NOT NULL UNIQUE,
  typ TEXT NOT NULL CHECK (typ IN ('samlingslokal','gästparkering','groventre')),
  max_deltagare INTEGER NOT NULL CHECK (max_deltagare > 0)
);
CREATE TABLE IF NOT EXISTS bokningar (
  id INTEGER PRIMARY KEY, utrymme_id INTEGER NOT NULL,
  kontaktperson TEXT NOT NULL,
  start TEXT NOT NULL, slut TEXT NOT NULL,            -- naive ISO to the minute, FR-4
  deltagare INTEGER NOT NULL CHECK (deltagare > 0),
  status TEXT NOT NULL DEFAULT 'bekräftad' CHECK (status IN ('bekräftad','avbokad'))
);
```

Deliberately, `bokningar.utrymme_id` carries **no** `REFERENCES` clause: the reference is
validated at the API level (404s below), and the successful `DELETE` of a utrymme performs
an explicit delete of its bokningar rows (FR-3) — the cascade is pinned as BEHAVIOR, never
as an FK mechanism, and the two tables never touch `units`, `members` or `transactions`.
The `namn` UNIQUE uses SQLite's default BINARY collation — the schema sets no COLLATE
clause anywhere (P-5) — so it is **case-sensitive and code-point exact** ("Samlingslokalen"
≠ "samlingslokalen"; NFC "Gästparkering" ≠ NFD decomposed form; acceptance rows 2 and 16).
`status`/`typ` words are the exact lowercase Swedish strings quoted above, UTF-8 bytes
(`å` = U+00E5, `ä` = U+00E4). The demo seed does NOT create utrymme or bokning rows: on a
fresh seed both lists are empty. `POST /api/seed/reset` (dev-only) additionally deletes
every `bokningar` row then every `utrymmen` row and re-seeds as today.

### FR-2 — Utrymmen: list + create

- `GET /api/uthyrning/utrymmen` → 200 `{"items": [...]}`, rows sorted by ascending `id`,
  each row exactly `{"id": <int>, "namn": <str>, "typ": <str>, "max_deltagare": <int>}`.
- `POST /api/uthyrning/utrymmen` body `{"namn", "typ", "max_deltagare"}` (all three
  required) → 201 the created row (same key set). `max_deltagare` must be an
  integer-valued JSON number — `60` and `60.0` are accepted, `60.5` is 422.
- Validation runs in this pinned order; the FIRST failing check raises, so mixed-invalid
  bodies have one deterministic response: (1) `namn` missing/blank (empty or whitespace-
  only) → 422 `"namn får inte vara tomt"`; (2) `typ` not exactly one of the three words →
  422 `"typ måste vara samlingslokal, gästparkering eller groventre"`; (3) `max_deltagare`
  present but not integer-valued → 422 `"max_deltagare måste vara ett heltal"`; (4) value
  ≤ 0 → 422 `"max_deltagare måste vara större än 0"`; (5) a live row already holds `namn`
  (code-point exact, FR-1) → 409 `"namn <Namn> finns redan"` — the value interpolated
  verbatim, mirroring the existing `beteckning`-duplicate idiom (P-5). Missing a required
  KEY entirely → the FastAPI default 422 (`{"detail": [...]}`), identical to existing
  endpoints. `namn` is stored and echoed verbatim (no trimming of inner spaces, no case
  folding, no Unicode normalization); `typ` matching is case-sensitive exact-lowercase.
- Multiple utrymmen of the SAME `typ` are fine — uniqueness is on `namn` ONLY.

### FR-3 — Utrymmen: delete (future-booking guard; history cascade pinned)

- `DELETE /api/uthyrning/utrymmen/{id}` → 204; unknown id → 404 `"utrymmet finns inte"`.
  Optional query parameter `as_of` (same strict minute-datetime format as FR-4; malformed
  → 422 `"as_of måste vara ett giltigt datum och tid på formatet YYYY-MM-DDTHH:MM"`) is the
  reference instant; it defaults to the server's current clock truncated to the minute.
- While any `bokningar` row with `utrymme_id` = id has `status = 'bekräftad'` AND `slut >`
  the reference instant → 409 `"utrymmet har framtida bokningar"` (an in-progress booking
  has `slut` in the future and therefore blocks — pinned reading). Avbokade rows never
  block, whatever their times. Comparison is chronological (for the pinned fixed-width
  naive format, lexicographic string order is identical — P-7).
- On 204 the delete **cascade-deletes history (pinned)**: every `bokningar` row of that
  utrymme — bekräftade AND avbokade, past and future — is deleted with it. Deleting a
  utrymme is the ONLY way a bokning row is ever removed (FR-5/Non-goals). A successful
  delete frees its `namn` for reuse: re-POST of the same `namn` → 201 (the registry is a
  live list, not an immutable ledger). The existing `DELETE /api/units/{id}` 409-check is
  PASS_TO_PASS-frozen and must not learn about `utrymmen`/`bokningar` (there is no FK
  between the new tables and `units` at all).

### FR-4 — Bokningar: list + create (the conflict rule)

- `GET /api/uthyrning/bokningar` → 200 `{"items": [...]}`, ALL rows including `avbokad`
  (the history list), sorted by `(start, id)` ascending, each row exactly
  `{"id": <int>, "utrymme_id": <int>, "kontaktperson": <str>, "start": <str>,
    "slut": <str>, "deltagare": <int>, "status": "bekräftad"|"avbokad"}`.
- `POST /api/uthyrning/bokningar` body `{"utrymme_id", "kontaktperson", "start", "slut",
  "deltagare"}` (all five required) → 201 the created row with `status` `"bekräftad"`.
  `status` is NEVER client-set: a created bokning is always bekräftad; a `status` key in
  the body is ignored.
- **Datetime format (pinned, one format everywhere):** `start`/`slut` are naive ISO
  datetimes to the MINUTE: exactly `YYYY-MM-DDTHH:MM` — shape regex `^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$`
  AND a real calendar date and real time (`fromisoformat` accepts: `2026-02-30T10:00`,
  `2026-02-10T24:00`, `2026-13-01T00:00` all fail). Seconds (`…T17:00:00`), `Z`, offsets
  and space separators are NOT accepted. No time zone anywhere: values are wall-clock
  strings compared as-is (clarifications Q3). Semantics mirror the app's existing strict
  ISO-date check `is_valid_iso_date` (P-2), extended from date to minute-datetime.
- Validation order (FIRST failure wins): (1) `utrymme_id` present but not integer-valued
  → 422 `"utrymme_id måste vara ett heltal"`; (2) `kontaktperson` missing/blank → 422
  `"kontaktperson får inte vara tom"` (free text, no member check — clarifications Q4);
  (3) `start` malformed → 422 `"start måste vara ett giltigt datum och tid på formatet YYYY-MM-DDTHH:MM"`;
  (4) `slut` malformed → 422 `"slut måste vara ett giltigt datum och tid på formatet YYYY-MM-DDTHH:MM"`;
  (5) `slut == start` → **400** `"bokningen kan inte vara tom — slut måste vara senare än start"`;
  (6) `slut < start` → **400** `"start får inte vara efter slut"` (never normalized or
  swapped); (7) `deltagare` present but not integer-valued → 422 `"deltagare måste vara
  ett heltal"`, else ≤ 0 → 422 `"deltagare måste vara större än 0"`; (8) `utrymme_id`
  names no existing utrymme → 404 `"utrymmet finns inte"`; (9) `deltagare >` that utrymmes
  `max_deltagare` → **400** `"utrymmet <Namn> tar högst <N> deltagare — angivet <D>"`
  (`<Namn>` the stored namn verbatim; EM DASH U+2014 before "angivet"; equality with the
  max is VALID — the cap is inclusive); (10) the CONFLICT RULE below.
- **THE CONFLICT RULE (pinned).** The new booking is interval `[start, slut)`, HALF-OPEN.
  It is REJECTED — 409 — iff there EXISTS a booking row with the SAME `utrymme_id`,
  `status = 'bekräftad'`, whose interval `[start', slut')` satisfies
  **`start' < slut AND start < slut'`**. Adjacency is legal: the previous booking's `slut`
  exactly equal to the new `start` does NOT overlap (`start' < slut` fails) → 201. Avbokad
  rows are invisible to the rule. Overlap across DIFFERENT utrymmen never conflicts (the
  rule is per-utrymme). When several existing bekräftade rows overlap, the response names
  the one with the SMALLEST id: 409 `"boken krockar med en befintlig bokning för <Namn>
  (<start'>-<slut'>)"` — the colliding row's raw stored strings joined by a plain hyphen-
  minus U+002D. The same half-open rule is the window-overlap rule of FR-6 — ONE overlap
  mechanism, two uses.

### FR-5 — Status machine (one-way; avbokad is history)

`PATCH /api/uthyrning/bokningar/{id}/status` body `{"status": "<word>"}`. Checks in order:
unknown id → 404 `"bokningen finns inte"`; `<word>` not one of the two machine words → 422
`"status måste vara bekräftad eller avbokad"`; then the machine (current → requested):

| current → requested | result |
|---|---|
| `bekräftad` → `avbokad` | **204** (no body); the row SURVIVES with `status` `"avbokad"` — history |
| `bekräftad` → `bekräftad` | 409 `"bokningen är redan bekräftad"` |
| `avbokad` → `bekräftad` | 409 `"bokningen är avbokad — gör en ny bokning i stället"` (re-confirm after avbokad is impossible — pinned; re-booking = a NEW POST, which may use the identical interval, FR-8 step 4) |
| `avbokad` → `avbokad` | 409 `"bokningen är redan avbokad"` |

`bekräftad → avbokad` is the ONLY legal transition (forward-only, one step). An avbokad row
is immediately invisible to FR-4's conflict rule, FR-6's calendar and FR-7's statistic, and
visible only in the full list. No GET ever mutates status; there is no other status route;
there is NO PUT/DELETE endpoint for bokningar — rows are immutable except this status flip,
and are removed only by the FR-3 cascade.

### FR-6 — Calendar: GET /api/uthyrning?fran=…&till=…

`GET /api/uthyrning?fran=<dt>&till=<dt>` lists the CONFIRMED timeline window. `fran` and
`till` are BOTH REQUIRED, same strict minute-datetime format as FR-4; malformed → 422
`"fran måste vara ett giltigt datum och tid på formatet YYYY-MM-DDTHH:MM"` (resp. `"till
…"`); missing key → FastAPI default 422; `fran > till` → 422 `"fran får inte vara större
än till"` — the message mirrored VERBATIM from the existing `GET /api/granskning` (P-3);
`fran == till` is legal and the empty half-open window lists nothing → 200 `{"items": []}`.
A bekräftad booking appears iff its `[start, slut)` overlaps the query window `[fran, till)`
by THE SAME half-open rule as FR-4: `start < till AND fran < slut`. A booking ENDING
exactly at `fran` (`slut == fran`) is excluded; one STARTING exactly at `till` is excluded;
one starting exactly at `fran` or ending exactly at `till` is included. Response → 200
`{"items": [...]}` with rows keyed EXACTLY like FR-4's list (no extra keys), sorted by
`(start, id)` ascending — the API sorts, the UI never re-sorts. Avbokad rows never appear.

### FR-7 — Månadsstatistik: GET /api/uthyrning/statistik?manad=YYYY-MM

`manad` is REQUIRED and must be exactly `^\d{4}-(0[1-9]|1[0-2])$` (regex mirrored from the
app's `_MANAD_YM_RE`, P-4); ANY other value (bare `"2"`, `"2026-13"`, `"202602"`, `"abc"`)
→ 422 `"manad måste vara YYYY-MM"` — strict like T03's reconciliation, NOT the transactions
filter that also accepts month numbers 1–12. Success → 200 exactly:

```json
{"manad": "2026-02",
 "utrymmen": [
   {"utrymme_id": 1, "namn": "Samlingslokalen", "antal_bokningar": 2,
    "utnyttjade_minuter": 225, "utnyttjade_timmar": 3.75},
   {"utrymme_id": 2, "namn": "Gästparkeringen", "antal_bokningar": 1,
    "utnyttjade_minuter": 135, "utnyttjade_timmar": 2.25}
 ]}
```

- Scope: `status = 'bekräftad'` rows only. **Attribution:** a booking belongs to the
  calendar month of its `start` (its `YYYY-MM` string prefix — the existing `datum`-prefix
  idiom, P-2 note), and its ENTIRE duration counts in that month. A booking crossing
  midnight/month end is NEVER split (a `2026-02-28T23:00 → 2026-03-01T01:15` booking is a
  February row with its full 135 minuter; clarifications Q10).
- `antal_bokningar` — count of the month's bekräftade bokningar for that utrymme.
- `utnyttjade_minuter` — `Σ (slut − start)` over exactly those rows, as **integer minutes**.
  Durations are whole minutes by the FR-4 format; the arithmetic is exact integer
  arithmetic (no float, no rounding — the truth of this endpoint is in the minuter).
- `utnyttjade_timmar` — a DERIVED display value: exactly `utnyttjade_minuter / 60`
  (IEEE double division of the int by the int 60). Tests assert the integer exactly and
  assert timmar equals their own recomputation of `min / 60` (same operation, zero
  tolerance); the pinned examples 225/60 = 3.75, 135/60 = 2.25, 90/60 = 1.5 are
  binary-exact by construction. No re-rounding anywhere (clarifications Q11).
- Every utrymme appears, with 0/0/0.0 where it has none (state, not error); rows sorted by
  ascending `utrymme_id`. With no utrymmen at all → `{"manad": "…", "utrymmen": []}` 200.

### FR-8 — Worked example of the interval math (hand-verified; every number below is
contractual and appears in the acceptance table)

Setup (fresh seed; POST these): utrymme U1 `{"namn": "Samlingslokalen", "typ":
"samlingslokal", "max_deltagare": 60}` → id 1; utrymme U2 `{"namn": "Gästparkeringen",
"typ": "gästparkering", "max_deltagare": 8}` → id 2.

| # | action | expected | why (half-open rule `a' < b AND a < b'`) |
|---|---|---|---|
| 1 | B1: U1, 2026-02-10T**17:00** → **18:30**, deltagare 20 | 201, bekräftad, **90 min** | no other row exists |
| 2 | B2: U1, 2026-02-10T**18:00** → 19:00 | **409** `"boken krockar med en befintlig bokning för Samlingslokalen (2026-02-10T17:00-2026-02-10T18:30)"` | B1'.start 17:00 < 19:00 ✔ AND 18:00 < B1.slut 18:30 ✔ → overlap |
| 3 | B3: U1, 2026-02-10T**18:30** → **20:45**, deltagare 45 | **201**, **135 min** | vs B1: B3.start 18:30 < B1.slut 18:30 **false** → adjacent is legal |
| 4 | B4 attempt: U1, 2026-02-12T10:00 → 11:00, **deltagare 61** | **400** `"utrymmet Samlingslokalen tar högst 60 deltagare — angivet 61"` | step (9) before any conflict scan |
| 5 | B4': U1, 2026-02-12T10:00 → 11:00, **deltagare 60** | 201 (**60 min**) | cap inclusive: `60 > 60` false |
| 6 | avboka B1 (`PATCH status "avbokad"`) | **204**; list shows B1 status `"avbokad"` | one-way flip, row survives |
| 7 | B5: U1, 2026-02-10T**17:00** → **18:30** (the IDENTICAL interval), deltagare 24 | **201** | avbokad rows invisible to the rule; B3 unaffected (18:30 adjacency, step 3 math) |
| 8 | statistik `2026-02` | U1: antal 3 (B5, B3, B4'), minuter 90+135+60 = **285**, timmar **4.75**; U2: 0/0/0.0 | bekräftade only; B1 excluded |
| 9 | U2: D: 2026-**02-28T23:00** → 2026-**03-01T01:15**, deltagare 4 | 201 (2026 is not a leap year: Feb has 28 days; duration = 60 + 75 = **135 min**) | different utrymme, no interaction with U1 rows |
| 10 | U2: C1: 2026-03-05T18:00 → 19:30, deltagare 2 | 201 (**90 min**) | |
| 11 | statistik `2026-02` | U1: antal 3, **285**, **4.75**; U2: antal 1, **135**, **2.25** (D counts in February by its start month, whole 135 min — never split at the month seam) | |
| 12 | statistik `2026-03` | U1: 0/0/0.0; U2: antal 1, **90**, **1.5** (D is NOT in March) | |
| 13 | calendar `?fran=2026-02-10T00:00&till=2026-02-11T00:00` | `items` = [B5, B3] in that order (`(start, id)`: 17:00 < 18:30); B1 (avbokad) absent; B4' on 02-12 outside window | window rule FR-6 |
| 14 | calendar `?fran=2026-02-10T18:30&till=2026-02-12T10:00` | `items` = [B3] only: B5 `slut 18:30 == fran` → `fran < slut` false → excluded; B4' `start 2026-02-12T10:00 == till` → `start < till` false → excluded | exact seam probes |
| 15 | DELETE U1 `?as_of=2026-02-12T11:00` | **204**: B5.slut 18:30 ≤ ref, B3.slut 20:45 ≤ ref, B4'.slut 11:00 > ref **false** (`slut == ref` is strict-`>` history), B1 avbokad never blocks → guard passes; every U1 bokning row (B1 avbokad included) is gone; U2's D and C1 survive; re-POST `"Samlingslokalen"` → 201 | cascade pinned; `slut == ref` = already history |
| 15b | DELETE U1 `?as_of=2026-02-12T10:59` | **409** `"utrymmet har framtida bokningar"` | one minute earlier, B4'.slut 2026-02-12T11:00 > ref → future |
| 15c | DELETE U1 `?as_of=2026-02-10T19:00` | **409** `"utrymmet har framtida bokningar"` | in-progress probe: B3 is mid-booking (start 18:30 ≤ ref < slut 20:45) → `slut > ref` true |

Hand-check of every duration: 18:30−17:00 = 90 ✔; 20:45−18:30 = 135 ✔; 11:00−10:00 = 90 ✔;
2026-02-28T23:00→2026-03-01T01:15 = 60+75 = 135 ✔. Sums: 90+135+60 = 285 ✔;
285/60 = 4.75 ✔ (binary-exact); 135/60 = 2.25 ✔; 90/60 = 1.5 ✔; all integer minutes.

### FR-9 — New SPA tab registered in the nav

A new tab with the exact label `Uthyrning` is added to the SPA nav between `Granskning` and
`Årsredovisning`, hash route `#/uthyrning`, rendered by a new ascii-named module
`web/js/views/uthyrning.js` exporting `render(el, params)` (the ARCHITECTURE filename rule).
The seven existing tabs keep their exact labels, hashes and relative order; unknown-route
behavior is unchanged.

### FR-10 — View behavior (strings pinned verbatim)

The view shows: heading `Uthyrning av gemensamma utrymmen`; a section `Utrymmen` (table:
Namn, Typ, Max deltagare; row action `Radera`) with primary button `Nytt utrymme` opening
the existing drawer (`openDrawer`) with fields `namn`, `typ` (select of the three words,
Swedish labels `Samlingslokal`/`Gästparkering`/`Groventre` posting the lowercase API words)
and `max_deltagare`; a primary button `Ny bokning` (drawer: utrymme select from the utrymmen
list, `kontaktperson`, `start` and `slut` as `datetime-local` inputs whose `YYYY-MM-DDTHH:MM`
value is posted AS-IS, `deltagare`); a section `Bokningar` listing the full history —
start and slut shown VERBATIM as the API strings (do NOT reuse `fmtDate` here: it slices to
10 chars and would lose the minutes; `fmtDate` itself is PASS_TO_PASS-frozen) — with a
status chip carrying a `data-status` attribute holding the exact API value and Swedish
labels `Bekräftad` / `Avbokad`, and an `Avboka` action on `bekräftad` rows ONLY; a section
`Bokningskalender` calling FR-6 with default window `fran = ${params.ar}-01-01T00:00`,
`till = ${params.ar}-12-31T23:59` (the global year parameter, reused not forked), rendering
the returned order untouched. A monthly strip shows the FR-7 statistic for January of the
globally selected year with labels `Bokningar` and `Utnyttjade timmar`. Avboka calls FR-5
then re-renders WITHOUT a full page reload. Any 400/404/409/422 from the API surfaces its
Swedish `detail` in the standard error banner (raw JSON never shown, api.js discipline).
While loading: the existing skeleton; with NO utrymmen: `emptyState` with title
`Inga utrymmen än` and description `Lägg till föreningens gemensamma utrymmen.`.
DESIGN.md posture otherwise (375px, tables, status badges). The API is reached only through
`api.js` (absolute paths forbidden).

### FR-11 — Persistence and reset hygiene

Rows live in the app's existing SQLite DB and survive a server restart (same
`BOSTADSRATT_DB`). `POST /api/seed/reset` clears both new tables (FR-1); after a reset both
GETs return `{"items": []}` and FR-7 returns `{"utrymmen": []}`. The existing 403-under-
`PUBLISH_MODE` posture of reset is unchanged.

### FR-12 — Docs stay true

`docs/ARCHITECTURE.md` gains the seven new route rows in its pinned API table, a file-tree
row for the new router module and the new view, and a DDL block for the two tables — an
EXTENSION only; no existing documented row changes (same rule as T04 PASS_TO_PASS #5).

## Non-goals

- No changes to any existing endpoint contract, table, seed row or view — response shapes,
  status codes and Swedish messages of everything listed in §Context stay byte-identical
  (PASS_TO_PASS). In particular the new tables never FK to `units`/`members`/`transactions`,
  so the units delete 409-check and the members CRUD cannot observe T14 at all.
- No relation to the bokföring: rental never writes `transactions`, no avgift is generated
  from a booking, no money concept exists in this ticket (the books stay the only place
  money lives — T04/T12 discipline).
- No editing of bookings: no PUT/DELETE on bokningar; correction = avboka + new POST. No
  editing of utrymmen: no PUT; delete (when guard-free) + re-create.
- No membership validation of `kontaktperson` (free text — clarifications Q4), no guest
  accounts, no login-per-booker.
- No time zones, no DST handling, no seconds, no clock-derived defaults in any tested leg
  (the delete-guard's default `as_of` is the ticket's only clock read and stays outside the
  sealed legs — P-10, recorded not silently claimed).
- No recurring/series bookings, no booking-request/approval flow (creation IS the
  confirmation: 201 = bekräftad), no reminders, no layout/floor-plan rendering.
- No availability-window rules beyond the conflict rule (no min/max duration, no buffer
  time between bookings, no blackout days).

## Acceptance surface

All checks run like the existing suite (see §Boot contract): `pytest` with
`fastapi.testclient.TestClient` on `app.main:app` against an isolated `BOSTADSRATT_DB` file,
plus content assertions on served SPA files. Each leg is assertable from a clean seeded DB
(each leg builds its own state through the POST endpoints).

| # | Leg (FR) | Check |
|---|---|---|
| 1 | Fresh seed | `GET /api/uthyrning/utrymmen` → `{"items": []}`; `GET /api/uthyrning/bokningar` → `{"items": []}`; `GET /api/uthyrning/statistik?manad=2026-02` → 200 `{"manad":"2026-02","utrymmen":[]}`; calendar with a valid window → 200 `{"items": []}` |
| 2 | FR-2 create + dup + case/codepoint | create U1 → 201, key set exactly the four pinned keys, `max_deltagare` 60; re-POST `"Samlingslokalen"` → 409 `"namn Samlingslokalen finns redan"`; POST `"samlingslokalen"` → **201** (case-sensitive); POST NFC `"Gästparkeringen"` then its NFD decomposition → both 201 (code-point exact) |
| 3 | FR-2 validation order | body `{"namn": "  ", "typ": "lokal", "max_deltagare": 0}` → 422 `"namn får inte vara tomt"` (first failure only); `typ "Samlingslokal"` (capital) → 422 typ-message; `max_deltagare` 60.5 → 422 heltal; −5 → 422 större än 0; missing `typ` key → default 422 shape `{"detail":[...]}` |
| 4 | FR-8 steps 1–3 | B1 → 201; B2 (overlap) → **409** with the EXACT pinned string incl. `(2026-02-10T17:00-2026-02-10T18:30)`; B3 (adjacent, `B1.slut == B3.start`) → **201** |
| 5 | FR-4 intervals 400 | `slut == start` (identical strings) → **400** `"bokningen kan inte vara tom — slut måste vara senare än start"`; `slut < start` → **400** `"start får inte vara efter slut"` (and NOT silently swapped — nothing is stored) |
| 6 | FR-4 datetime format | `start` `"2026-02-10T17:00:00"` (seconds), `"2026-02-10 17:00"` (space), `"2026-02-10T24:00"`, `"2026-02-30T10:00"`, `"2026-02-10"` (date-only) → all 422 start/slut-message per order; valid `"2026-02-10T17:00"` → 201 |
| 7 | FR-4 capacity | FR-8 step 4 → **400** exact string (EM DASH); step 5 deltagare == max → 201; U2 booking with 9 (max 8) → 400; unknown `utrymme_id` 999 → **404** `"utrymmet finns inte"` (step 8 fires before capacity — body also carries deltagare 500) |
| 8 | FR-4 cross-utrymme | U1 booked 17:00–18:30 (B1 live); U2 booked the IDENTICAL interval → 201 (rule is per-utrymme) |
| 9 | FR-5 machine | avboka B1 → **204**; list row still present, status `"avbokad"`; second avboka → 409 `"bokningen är redan avbokad"`; re-confirm `"bekräftad"` → 409 `"bokningen är avbokad — gör en ny bokning i stället"`; bekräftad→bekräftad → 409 `"bokningen är redan bekräftad"`; word `"klar"` → 422; unknown id → 404 |
| 10 | FR-8 step 7 | re-POST the IDENTICAL freed interval → **201** (avbokad row untouched in list) |
| 11 | FR-7 statistik | after FR-8 steps 1–10 (U1 has live B5+B3+B4' + avbokad B1; U2 has D + C1): `2026-02` → U1 antal 3, **285**, **4.75**; U2 antal 1, **135**, **2.25**; `2026-03` → U2 antal 1, **90**, **1.5** (D NOT split into March), U1 0/0/0.0; integer minutes asserted exactly; timmar asserted `== min / 60` recomputed |
| 12 | FR-7 manad strictness | `"2026-13"`, `"2"`, `"202602"`, missing → 422 `"manad måste vara YYYY-MM"` (missing → default 422 shape); future month with zero bookings → 200 zeros (state not error) |
| 13 | FR-6 calendar + seam | step 13 window → items `[B5, B3]` order, keys exactly the seven bokning keys, B1 absent; step 14 seam → `[B3]` only; `fran > till` → 422 `"fran får inte vara större än till"` byte-identical to granskning's; malformed fran → 422 message; `fran == till` → 200 `{"items": []}`; missing both params → default 422 |
| 14 | FR-3 delete guard | FR-8 steps 15–15c exactly (guard boundary one minute apart, 409↔204 flip; 204 then cascade: `GET /bokningar` contains NO row with the dead utrymme_id, U2's rows survive; re-POST freed namn → 201); unknown id → 404; malformed `as_of` → 422; unknown-id with as_of → 404 (404 before guard) |
| 15 | FR-11 | second `TestClient` on the same DB file sees the rows; `POST /api/seed/reset` → both lists empty, statistik `{"utrymmen": []}` |
| 16 | FR-9/FR-10 SPA | crawler module-graph BFS from served `index.html` reaches `/js/views/uthyrning.js`; that file contains verbatim `Uthyrning av gemensamma utrymmen`, `Nytt utrymme`, `Ny bokning`, `Avboka`, `Bokningskalender`, `data-status`, `Bekräftad`, `Avbokad`, `Inga utrymmen än`; `GET /js/router.js` contains the quoted route key `uthyrning` and the quoted label `Uthyrning`; all seven existing labels and hashes still present |
| 17 | middleware/gate | a `GET /api/uthyrning/utrymmen` response carries `Cache-Control: no-store`; with the door env set (collection posture) an unauthenticated request to a new route gets the same 401 door page as any existing route |

## Edge cases and error behavior

- **E1 — adjacency seam (FR-8 step 3 / acceptance 4):** `previous.slut == next.start` is
  NOT an overlap under `[start, slut)`; the closed-interval alternative would make back-to-
  back bookings impossible, and the board's actual calendar is back-to-back (clarifications
  Q8).
- **E2 — avbokad frees, never deletes (steps 6–7):** identical-interval re-booking after a
  cancellation is 201, and the avbokad row is still in `GET /bokningar` — history and free
  slot coexist.
- **E3 — cross-month booking counts whole in its start month (steps 9–12):** D
  (`2026-02-28T23:00→2026-03-01T01:15`) is a February row with all 135 minuter and is
  absent from March entirely; no midnight split, no proration (clarifications Q10).
- **E4 — empty and backwards intervals are 400, not 422 (acceptance 5):** well-formed but
  semantically impossible; never normalized, never stored (clarifications Q1/Q2).
- **E5 — capacity vs conflict order (step 4):** a too-large deltagare count on an
  OVERLAPPING slot still answers the 400 capacity message (check 9 before 10) — the board
  sees the capacity fact first.
- **E6 — window seams (step 14):** ending exactly at `fran` and starting exactly at `till`
  are both excluded by the same half-open mechanism as the conflict rule; a booking fully
  inside, or exactly equal to, the window is included.
- **E7 — delete guard boundary (15/15b):** `slut > ref` strict — a booking ending exactly
  AT the reference instant is already history; in-progress bookings (slut > ref) block.
  Avbokad rows never block. The 204 removes ALL rows (history cascade, pinned).
- **E8 — namn identity is byte identity (acceptance 2):** case differences and NFC/NFD
  differences are DIFFERENT names (BINARY collation, P-5 proof); the conflict rule and
  uniqueness never do fuzzy matching; `kontaktperson` is never used for identity (Q5).
- **E9 — empty states are 200:** no utrymmen → empty lists/zeros everywhere; empty calendar
  window (including `fran == till`) → 200 empty; only malformed input or unknown ids 4xx.

## Boot contract (mirror of the frozen T03/T04 posture; pinned here so the sealed suite and
a code-blind builder agree without reading the repo)

- Tests: `python -m pytest tests/ -q` from the repo root; `TestClient(app.main:app)`;
  `BOSTADSRATT_DB` env to a fresh scratch file per module (the existing `tests/test_api.py`
  pattern); existing `tests/conftest.py` collection posture (door env armed at import time,
  which skips the DemoWriteGuard token bucket; `PUBLISH_MODE` unset so `POST /api/seed/reset`
  answers 200). New T14 tests may be ADDED as new files only.
- Server legs (if any): entry `python app/server.py` from repo root, binds `PORT` env
  (clone default 8651) on loopback; DB via `BOSTADSRATT_DB`; harness may arm the door with
  cookie `syrsan_door`.
- SPA legs: BFS over the served page's import graph (script srcs + `from`/`import()`
  specifiers, urljoin-resolved) — no path guessing; content assertions on served files.
- Money/tolerance convention inside THIS ticket: no money at all; durations are INTEGER
  minutes and asserted exactly; `utnyttjade_timmar` is asserted equal to the test's own
  recomputed `minuter / 60` (binary-exact for the pinned examples; no floating-point
  tolerance is introduced anywhere).

## Definition of PASS_TO_PASS

The suite the task studied must pass unchanged, files and assertions intact:
`tests/test_api.py`, `tests/test_cache_headers.py`, `tests/test_demo_guard.py`,
`tests/test_door.py`, `tests/test_granskning.py`, `tests/test_kalkyl.py`,
`tests/test_kalkyl_seed.py`, `tests/test_publish_gate.py` (with `tests/conftest.py` posture
preserved). Existing routes unchanged: app boots; `/api/units` CRUD + its rights+transactions
delete 409-check, `/api/members`, `/api/rights`, `/api/transactions` (incl. filters, the
`manad` 1–12 acceptance, create-time `400 "enhets-id finns inte"`, totals),
`/api/transactions/bulk-avgift`, `/api/import/transactions.csv`, `/api/kalkyl`,
`/api/granskning` (incl. `"fran får inte vara större än till"`), `/api/redovisning/*` (incl.
the `"okänt år"` 404), `/api/bokslut`, `/api/assumptions`, `/api/seed/reset` respond exactly
as today (shapes, codes, Swedish messages). The seven existing SPA tabs keep exact labels,
hashes and order; `years.js`, `ui.js` (incl. `fmtDate`) and the year selector are reused,
not forked or modified.

## Data and seed hooks

- Seed is UNCHANGED (36 units `1/1…6/6`, 10 members Lindqvist–Larsson, tx 2023–2025,
  bokslut 2023+2024, assumptions, granskningsdemo rows, `" (demo)"` suffixes). New tables
  start EMPTY — acceptance #1's empties are the natural starting assertion.
- All test data is constructed through the new POST endpoints (no DB poking, no new seed
  rows, no new seed parameters). `as_of` (FR-3) and the explicit `fran`/`till`/`manad`
  parameters are the built-in determinism hooks: no sealed leg depends on the wall clock
  (P-10).
- `POST /api/seed/reset` restores the empty-new-tables posture (FR-11).

## Absence-proof

`git grep -il <term>` over the clone (all tracked files), VERIFIED 2026-12-18 at HEAD
`9a9402f` (clean tree). Exit 1 = no match (the empty result IS the proof):

```
uthyrning:     exit=1 (zero hits)
utrymme:       exit=1 (zero hits)
utrymmen:      exit=1 (zero hits)
deltagare:     exit=1 (zero hits)
kontaktperson: exit=1 (zero hits)
samlingslokal: exit=1 (zero hits)
gästparkering: exit=1 (zero hits)
groventre:     exit=1 (zero hits)
avboka:        exit=1 (zero hits)
bekräftad:     exit=1 (zero hits)
```

**Feature-term nuance, recorded so the freeze trail is honest:** the plain word `bokning`
is NOT claimed absent — exactly ONE incidental hit exists, README.md:5
(`"transaktioner (enskilda + bulk-avgiftsbokning), nyckeltal och avgiftskalkyl med"`, README
prose describing the EXISTING bulk fee-BOOKING feature — booking avgifter into the ledger —
not the common-space booking feature). No collision exists: the feature's own identifiers
(`/api/uthyrning/*`, tables `utrymmen`/`bokningar`, columns `namn`-as-utrymme-key,
`kontaktperson`, `deltagare`, statuses `bekräftad`/`avbokad`) have zero hits, and the one
hit is semantically about monthly-fee bookkeeping, a different domain word (`bokföra`) than
this ticket's `boka`-a-room. Likewise the bare column word `namn` already exists elsewhere
(`members.fornamn/efternamn`, the FORENING json key) — no cross-table collision, `namn` is
new-table-local; recorded rather than silently claimed.

## Pins on existing facts (verified 2026-12-18 at HEAD `9a9402f`; each names its source)

- **P-1 — boot & error shape.** Entry `python app/server.py` binds `PORT` (default 8651);
  error bodies from manual raises are `{"detail": <str>}`; FastAPI's default
  `{"detail": [...]}` applies to missing-key cases (sources: `app/main.py`, `app/server.py`,
  `app/r_tx.py` raises).
- **P-2 — the ISO-date helper.** The app's existing strict check is `is_valid_iso_date` in
  `app/r_tx.py` (regex `^\d{4}-\d{2}-\d{2}$` AND `datetime.date.fromisoformat`), also
  imported by `app/r_import.py`; `app/domain.py` contains NO date helper (note for the
  record: the orchestrator's dispatch brief said "domain.py dates"; the helper VERIFIABLY
  lives in `r_tx.py` — the SEMANTICS, not the file, are what mirror). What `domain.py`
  carries is the ISO **string-prefix** idiom (`datum[:4]`, `startswith(str(ar))`) that
  FR-7's start-month attribution mirrors.
- **P-3 — the fran/till mirror.** `app/r_granskning.py` validates `fran > till` →
  `HTTPException(422, "fran får inte vara större än till")` — FR-6 reuses that check
  structure and that message VERBATIM; FR-6's own format errors use the FR-4 datetime
  message (granskning's fran/till are year ints — only the validation idiom and message
  mirror, the types are T14's).
- **P-4 — the manad regex.** `_MANAD_YM_RE = ^\d{4}-(0[1-9]|1[0-2])$` in `app/r_tx.py`
  (also the `BulkIn.manad` pattern). T14 pins strict YYYY-MM only, mirroring T03's pinned
  reading for month-keyed reads (a bare 1–12 is the transactions filter's feature; it does
  NOT extend here).
- **P-5 — duplicate 409 idiom + collation PROOF.** `create_unit` raises 409
  `f"beteckning {body.beteckning} finns redan"` on `sqlite3.IntegrityError` over a UNIQUE
  column (source: `app/r_units.py`). `git grep -in COLLATE` over the clone: **zero hits** —
  no COLLATE clause anywhere, so every UNIQUE uses SQLite's default BINARY collation.
  PROVEN 2026-12-18 on stdlib sqlite3: `"Samlingslokalen"` + `"samlingslokalen"` → both
  insert (case-SENSITIVE); exact duplicate → IntegrityError; NFC `Gäst…` + NFD `Gäst…` →
  both insert (code-point EXACT). FR-1/FR-2 pin this as observable behavior.
- **P-6 — the reference-guard delete idiom FR-3 mirrors.** `app/r_units.py::delete_unit`:
  a reference-count probe first, then 409 with a Swedish `"… refereras av …"`-style message;
  the units 409-check itself (rights+transactions only) is PASS_TO_PASS-frozen and never
  learns about utrymmen/bokningar.
- **P-7 — list orderings + string/time equivalence.** Transactions list `ORDER BY datum,
  id` (source: `app/r_tx.py`). For the pinned fixed-width naive format `YYYY-MM-DDTHH:MM`
  (and `YYYY-MM-DD` dates), lexicographic order of the stored strings equals chronological
  order — `(start, id)` is therefore a plain SQL sort, and `slut > ref` a plain string
  comparison; FR-3/FR-4/FR-6 rely on exactly this equivalence.
- **P-8 — SPA surface facts of FR-9/FR-10.** `web/index.html` loads `./js/router.js`
  (relative); `web/js/router.js` `ROUTES` is the seven-entry array quoted in §Context;
  `web/js/ui.js` exports `fmtKr`, `fmtKr2`, `fmtDate` (10-char slice — see FR-10's do-not-
  reuse note), `el`, `field`, `formDataJson`, `openDrawer`, `toast`, `emptyState`,
  `skeletonList`, `monthLabel`; the global year comes via `params.ar`; `api.js` derives its
  base from the document URL (absolute paths forbidden) and surfaces `detail` strings in
  the error banner (source: `web/js/`).
- **P-9 — middleware coverage.** `NoStoreApi` tags every response whose path contains
  `/api/` (substring test) — `/api/uthyrning*` inherits `no-store` with no work; door-gate
  wraps the static mount and all `/api/**`; DemoWriteGuard applies only while the door is
  UNSET (source: `app/main.py`, `app/door.py`, `app/demo_guard.py`).
- **P-10 — clock discipline.** The existing app reads NO clock in any request path
  (`as_of` has zero hits in the clone; the T04 as_of is that spec's own invention, not app
  code — verified `git grep -n as_of`, zero hits). T14's FR-3 default reference (server
  now, truncated to minute) is the ticket's only clock read; every sealed leg passes
  `as_of`/`fran`/`till`/`manad` explicitly, and the default leg is deliberately out of the
  sealed table — recorded, not silently claimed as covered.
- **P-11 — `{"items": [...]}` wrapper.** Every existing list GET uses `{"items": [...]}`
  (units, transactions, members, rights) — FR-2/FR-4/FR-6 reuse it (source: `app/r_units.py`
  etc.). The statistik GET is NOT a row list, so FR-7's named-keys shape is deliberate.

## Amendments (pre-freeze)

Append-only section (nothing above it changes after freeze). This draft carries no
amendments yet — MC 13495 oracle screening of the sealed tests will append its pins here at
freeze time.
