# T10 — Parkeringsplatser och kö (parking register + ordered waiting queue)

Task spec for the BRF Syrsan admin app (FastAPI + stdlib sqlite3 backend in `app/`, vanilla
ES-module SPA in `web/`, pytest suite in `tests/`). Authored against the read-only clone at
HEAD `9a9402f`. This ticket EXTENDS the app: nothing existing (units/members/rights CRUD,
transactions, import, kalkyl, granskning, redovisning, the nav router, the demo seed, the
door-gate, the demo write-guard) is re-specified here and nothing existing changes.
API shapes, statuses, Swedish error strings and UI copy are byte-binding; internal storage
design is the builder's choice within the pinned behavioral constraints. Swedish UI/error
strings are verbatim; everything else is English. A task spec enumerates its whole acceptance
contract, so it exceeds the 150-line report norm.

## §Context — existing-app facts (self-contained: this section plus the FRs is the whole brief)

- **Boot contract.** Python 3 + FastAPI + uvicorn, stdlib `sqlite3` only. From the repo root:
  `BOSTADSRATT_DB=<path-to-db-file> python -m uvicorn app.server:app --host 127.0.0.1 --port <PORT>`
  (`PORT` env, fallback **8651**; `app/server.py` exposes the same ASGI `app` as `app.main`).
  The DB file path comes from env `BOSTADSRATT_DB`; unset means `bostadsratt.db` at repo root.
  First connect creates tables and demo-seeds — unless `PUBLISH_MODE=1`.
- **Dev seed/reset idiom.** `POST /api/seed/reset` → `200 {"ok": true}`: wipes ALL data tables
  and re-seeds the demo dataset. Dev-only: 403 only under `PUBLISH_MODE=1`, which the test
  harness does not set. T10 extends the wipe to its two new tables (FR-11).
- **Error shape.** JSON `{"detail": ...}`. 404/409 and every explicit 422 carry a Swedish
  string raised as `HTTPException(422, "<svensk text>")` (the app's own idiom, e.g.
  `raise HTTPException(422, "manad måste vara YYYY-MM eller ett månadsnummer 1–12")`).
  Non-integer values in int path parameters produce FastAPI's default validation body
  (`{"detail": [ ... ] }`) — no acceptance leg pins that shape.
- **Money discipline of the existing app.** Bokföring money is REAL kr in `transactions` —
  untouched here. T10's own money is **integer öre** (FR-1): the register never writes to,
  reads from or converts against `transactions`.
- **Test posture (mirrors the existing suite).** pytest + `fastapi.testclient.TestClient` on
  `app.main:app`, isolated `BOSTADSRATT_DB` scratch file per test module. `tests/conftest.py`
  sets `SYRSAN_DOOR_TOKEN` at collection time (import-time guard posture) and clears it before
  tests run. A new router included from `app/main.py` inherits door-gate, `no-store` on `/api/`
  and, when the door is unset, the DemoWriteGuard — no separate wiring.
- **Module/naming rule.** One concern per file, ascii filenames (`r_parkering.py`,
  `views/parkering.js`; `parkeringsplatser.js` is the forbidden dialect). Views export
  `render(el, params)`; the SPA is static files in `web/`, `index.html` loads `./js/router.js`
  (relative module src), routes are the `ROUTES` array in `router.js`.
- **SPA idioms (reuse, do not fork).** `web/js/ui.js`: `el`, `emptyState({title, desc})`
  (renders class `empty-state`), `banner-error` blocks, sv-SE helpers `fmtKr2` (two-decimal
  kr), `fmtDate`, `monthLabel`; `web/js/api.js` throws `Error(detail)` — a view must surface
  the Swedish `detail` in the standard error banner, raw JSON is never shown.
- **Existing nav (verbatim, PASS_TO_PASS).** Exactly seven tabs, labels in order:
  **Översikt, Lägenheter, Medlemmar, Ekonomi, Kalkyl, Granskning, Årsredovisning**
  (hashes `oversikt, enheter, medlemmar, ekonomi, kalkyl, granskning, arsredovisning`).
- **Seed facts a builder may rely on.** 36 units, beteckning `1/1`–`6/6` (floors 1–6, six per
  floor; inserted in that order so seed ids are 1–36, e.g. `2/1`→7, `2/2`→8, `2/3`→9; tests
  resolve ids by beteckning via `GET /api/units`, never by hard-coded id); 10 members
  (Lindqvist…Larsson); transactions 2023–2025; `assumptions` singleton; bokslut 2023–2024.
  **No parking rows exist in the seed — the new tables start empty.**
- **Existing deletion contract (PASSES THROUGH).** `DELETE /api/units/{id}` → 204, or 409
  `"enheten refereras av rättighet eller transaktioner"` ONLY while rights/transactions
  reference the unit. Parking rows must NEVER enter that check, must not cascade, and must
  not block the delete (E5).

## User story

Som styrelsemedlem i BRF Syrsan förvaltar jag föreningens parkeringsplatser — garage och
utomhus, för bil och mc — med en mångadsavgift per plats. Hyresgästerna står i kö per
yttyp när en plats blir ledig. Idag sköts kön i ett kuvert. Jag vill i appen se registret,
en kö per yta i en bestämd ordning, själv kunna **erbjuda** en ledig plats till huvudet i
kön — med acceptera/tacka-nej där ett nej roterar erbjudandet till nästa — samt statistik
över beläggning per yta och köns väntetidor.

## Endpoint summary (byte-exact; full contracts per FR below)

| Method + path | Body | Success | Failure details (all `{"detail": …}`) |
|---|---|---|---|
| GET `/api/parkering/platser` | — | 200 `{"items":[row,…]}` (FR-1) | — |
| POST `/api/parkering/platser` | `{nummer, yta, manadsavgift_ore}` | 201 row, `status "ledig"` | 422 ×3 (FR-2); 409 `nummer {nummer} finns redan` |
| DELETE `/api/parkering/platser/{id}` | — | 204; queue rows revert to `ko` (FR-3) | 404 `platsen finns inte` |
| GET `/api/parkering/ko[?yta=bil\|mc]` | — | 200 `{"items":[row,…]}` (FR-6) | 422 `yta måste vara bil eller mc` |
| POST `/api/parkering/ko` | `{unit_id, yta, anmald_datum}` | 201 row, `status "ko"` | 404 `enheten finns inte`; 422 ×2; 409 `enheten finns redan i kön för den ytan` |
| DELETE `/api/parkering/ko/{id}` | — | 204 (any status; place frees/offer evens) | 404 `ko-posten finns inte` |
| POST `/api/parkering/erbjudanden` | `{plats_id}` | 201 offer (FR-7) | 404 `platsen finns inte`; 409 `platsen är inte ledig`; 409 `kön för den ytan är tom` |
| POST `/api/parkering/erbjudanden/{plats_id}/accept` | — | 200, row → `kopplad` | 404 `inget erbjudande gäller för den platsen` |
| POST `/api/parkering/erbjudanden/{plats_id}/tacka-nej` | — | 200 `{frangagen_ko_id, rotated_till}` (FR-9) | 404 same accept-guard message |
| GET `/api/parkering/statistik[?as_of=YYYY-MM-DD]` | — | 200 (FR-10 fixed shape) | 422 `as_of måste vara ett giltigt ISO-datum (YYYY-MM-DD)` |

## Functional requirements

### FR-1 — The register: GET /api/parkering/platser
New storage (reference DDL in §Data and seed hooks; storage shape is free, behavior is not):
a parking place has `nummer` (TEXT, **unique**), `yta` ∈ {`bil`, `mc`} and
`manadsavgift_ore` (INTEGER öre ≥ 0 — money is exact öre, never floats).
`GET /api/parkering/platser` → 200 `{"items": [...]}` sorted by `id` ascending, each item exactly:

```json
{"id": 1, "nummer": "P1", "yta": "bil", "manadsavgift_ore": 25000,
 "status": "ledig", "unit_id": null, "beteckning": null}
```

`status` is `"kopplad"` if a queue row currently links a unit to the place, `"erbjuden"` if
an active offer links a queue row to it, else `"ledig"`; `unit_id`/`beteckning` are that
queue row's unit (live-joined; `beteckning` null if the unit was deleted — E5) or
`null`/`null` on a ledig place. Invariant (structural, see FR-4/FR-7): at most ONE queue row
references a given place at any time.

### FR-2 — POST /api/parkering/platser
Body `{"nummer": <str>, "yta": <str>, "manadsavgift_ore": <int>}`. Success → 201, the full
row in FR-1 shape with `"status": "ledig"`, `"unit_id": null`, `"beteckning": null`.
Failures (all `{"detail": ...}`):
- empty/whitespace `nummer` → 422 `"nummer får inte vara tomt"`;
- `yta` ∉ {`bil`, `mc`} → 422 `"yta måste vara bil eller mc"`;
- non-integer or negative `manadsavgift_ore` → 422
  `"manadsavgift_ore måste vara ett heltal (öre) och får inte vara negativt"`;
- duplicate `nummer` (case-sensitive byte comparison) → 409 `"nummer P1 finns redan"`
  (the app's units idiom: `f"nummer {nummer} finns redan"`).

### FR-3 — DELETE /api/parkering/platser/{id}
Unknown id → 404 `"platsen finns inte"`. Success → 204; the place row is gone. **Queue rows
survive a place deletion** (pinned reading): a queue row with `status` `"kopplad"` or
`"erbjuden"` pointing at the deleted place reverts to `status` `"ko"`, `plats_id` null — the
unit is FREED back into the queue at its original position (`anmald_datum` and `id`
unchanged, so the (anmald_datum, id) ordering places it exactly where it was). A later
`accept`/`tacka-nej` for the deleted place is a 404 (no offer survives its place).

### FR-4 — Join the queue: POST /api/parkering/ko
Body `{"unit_id": <int>, "yta": <str>, "anmald_datum": <str>}`. One queue row per (unit, yta)
— a unit can hold **at most one place (and one queue seat) per yta-typ**; `bil` + `mc`
independently are fine. Success → 201, the row in FR-6 shape with `"status": "ko"`,
`"plats_id": null`. Failures:
- unknown `unit_id` → 404 `"enheten finns inte"` (existing wording, byte-identical);
- malformed `anmald_datum` (not a real ISO `YYYY-MM-DD`) → 422
  `"anmald_datum måste vara ett giltigt ISO-datum (YYYY-MM-DD)"`;
- `yta` invalid → 422 `"yta måste vara bil eller mc"`;
- the unit already has a row for that `yta` in ANY status (`ko`, `erbjuden`, `kopplad`) →
  409 `"enheten finns redan i kön för den ytan"` — a re-join is never silently idempotent
  (clarifications "Joining twice").

### FR-5 — Leave the queue: DELETE /api/parkering/ko/{id}
Unknown id → 404 `"ko-posten finns inte"`. Success → 204 for ANY status. This is the board's
leave/release action: deleting a `kopplad` row also frees its place (back to `"ledig"`);
deleting an `erbjuden` row evaporates that offer (place back `"ledig"`). No endpoint changes
a `kopplad` link in place — the only un-link paths are this DELETE (the unit gives up the
place) and FR-3 (the place itself is deleted).

### FR-6 — GET /api/parkering/ko
`GET /api/parkering/ko[?yta=bil|mc]` → 200 `{"items": [...]}`. Optional `yta` filter; an
invalid `yta` value → 422 `"yta måste vara bil eller mc"`. Items sorted by `yta` ascending
(`bil` before `mc`), then **`(anmald_datum, id)` ascending** — this total order IS the queue
order (earlier sign-up first; ties broken by smaller row id); position 1 is the queue head.
Each item exactly:

```json
{"id": 4, "unit_id": 8, "beteckning": "2/2", "yta": "bil",
 "anmald_datum": "2026-01-05", "status": "ko", "plats_id": null}
```

`status` ∈ `"ko"` | `"erbjuden"` | `"kopplad"`; `plats_id` non-null exactly when
`status ∈ {erbjuden, kopplad}`.

### FR-7 — The offer: POST /api/parkering/erbjudanden
Body `{"plats_id": <int>}` — the board points one ledig place at the queue head. The target
is the FIRST row (FR-6 order) whose `yta` equals the place's `yta` AND whose `status` is
`"ko"`; it flips to `"erbjuden"` with `plats_id` set. Success → 201 exactly:

```json
{"plats_id": 1, "yta": "bil", "ko_id": 4, "unit_id": 8, "beteckning": "2/2",
 "status": "erbjuden"}
```

Failures:
- unknown `plats_id` → 404 `"platsen finns inte"`;
- the place is referenced by any queue row already (`erbjuden` or `kopplad`) → 409
  `"platsen är inte ledig"` (two places may be offered side-by-side; one place is never
  offered twice);
- no row of that yta has status `"ko"` (queue empty for that yta, or every row already
  erbjuden/kopplad) → 409 `"kön för den ytan är tom"` — the place stays ledig; nothing
  changes in the DB on any failure.

### FR-8 — Accept: POST /api/parkering/erbjudanden/{plats_id}/accept
Applies only while an offer is active (some row has `status "erbjuden"` with that
`plats_id`). No active offer → 404 `"inget erbjudande gäller för den platsen"`. Success →
200 `{"plats_id": 1, "ko_id": 4, "unit_id": 8, "beteckning": "2/2", "status": "kopplad"}`
and the row flips `erbjuden → kopplad` (`plats_id` unchanged). The place now shows
`"kopplad"` with that unit (FR-1).

### FR-9 — Decline + rotation: POST /api/parkering/erbjudanden/{plats_id}/tacka-nej
No active offer → 404 `"inget erbjudande gäller för den platsen"`. Otherwise, in ONE call:
the declining row is DELETED (declining = no longer waiting for that yta — clarifications
"Tacking nej"); the SAME place is then immediately re-offered to the next row with status
`"ko"` in FR-6 order, if one exists. Response 200 exactly:

```json
{"frangagen_ko_id": 4, "rotated_till": {"ko_id": 7, "unit_id": 9, "beteckning": "2/3"}}
```

`rotated_till` is `null` when no waiting row remains — then the place is `"ledig"` again.
Rotation is server-side and automatic; the board never re-clicks.

### FR-10 — Statistics: GET /api/parkering/statistik
`GET /api/parkering/statistik[?as_of=YYYY-MM-DD]` → 200; `as_of` defaults to the server's
current ISO date; malformed → 422 `"as_of måste vara ett giltigt ISO-datum (YYYY-MM-DD)"`.
Both yta-typers ALWAYS appear, fixed zero-shape (never null, never an error — clarifications
"Empty kö and empty register"):

```json
{"as_of": "2026-03-15",
 "platser": [{"yta": "bil", "antal_platser": 2, "antal_kopplade": 1,
              "antal_erbjudna": 1, "antal_lediga": 0, "belaggning_pct": 50.0},
             {"yta": "mc", "antal_platser": 0, "antal_kopplade": 0,
              "antal_erbjudna": 0, "antal_lediga": 0, "belaggning_pct": 0.0}],
 "kor": [{"yta": "bil", "antal_i_ko": 1, "vantetid_dagar_max": 14,
          "vantetid_dagar_medel": 14.0},
         {"yta": "mc", "antal_i_ko": 0, "vantetid_dagar_max": 0,
          "vantetid_dagar_medel": 0.0}]}
```

Definitions (pure function of current rows + `as_of`): per yta —
`antal_platser` = place rows; `antal_kopplade` / `antal_erbjudna` = queue rows with that
status whose place has that yta; `antal_lediga` = `antal_platser − antal_kopplade −
antal_erbjudna`; `belaggning_pct` = `round(antal_kopplade * 100 / antal_platser, 1)`, and
`0.0` when `antal_platser` is 0. Queue side — rows with `status ∈ {ko, erbjuden}` AND
`anmald_datum <= as_of`: `antal_i_ko` = count; `vantetid_dagar` per row = whole-day
difference `as_of − anmald_datum` (0 on the same day; rows in the future are excluded);
`vantetid_dagar_max` = max (`0` when empty); `vantetid_dagar_medel` = `round(mean, 1)`
(`0.0` when empty). Rounding = Python `round` (the app's existing money-rounding idiom).

### FR-11 — Persistence and seed/reset
Rows live in the app's existing SQLite DB (`BOSTADSRATT_DB`) and survive a server restart.
`POST /api/seed/reset` ALSO wipes the two parking tables — after a reset `GET …/platser`
and `GET …/ko` return empty `items` and statistik shows the fixed zero-shape.

### FR-12 — New SPA view "Parkeringsplatser och kö"
A nav tab labelled exactly **"Parkeringsplatser och kö"** is appended as the LAST entry of
the existing hash-router nav (same mechanism as earlier tasks), hash `parkering`, rendered by
a new ascii module `web/js/views/parkering.js` (`export function render(el, params)`).
The seven existing tabs keep exact labels, hashes and order. The view follows DESIGN.md
(skeleton while loading, `.empty-state`, 375px, money right-aligned) and reuses `ui.js`
helpers. Verbatim Swedish copy the suite content-checks on the served module: heading
`Parkeringsplatser och kö`; section headings `Parkeringsplatser`, `Kö`, `Statistik`; status
chip labels `Ledig`, `Erbjuden`, `Kopplad` (queue rows show `I kö` for `ko`); action buttons
`Erbjud plats` (on a ledig place), `Acceptera`, `Tacka nej`, `Lämna kön`, `Ta bort plats`;
register form submit `Ny plats`; join form submit `Skriv upp i kö`; empty states (via
`emptyState`) titles `Inga parkeringsplatser` and `Kön är tom`. Kö lists render head-first
in FR-6 order; månadavgift displays via `fmtKr2` from `manadsavgift_ore / 100` (e.g.
`250,50 kr`); statistik renders the FR-10 numbers. API failures surface the Swedish `detail`
in the standard `.banner-error` banner — raw JSON is never shown (api.js discipline).

### FR-13 — Docs stay true
`docs/ARCHITECTURE.md` gains a router row and the new endpoint rows in its pinned API table;
no other documented contract changes.

## Worked example (normative — hand-derived; every step is an acceptance leg)

Fresh seed. Resolve units by beteckning via `GET /api/units`: A = `2/1` (seed id 7),
B = `2/2` (seed id 8), C = `2/3` (seed id 9), D = `2/4` (seed id 10). Queue-row ids below
are assigned in join order: B→1, A→2, C→3, D→4.

| # | Action | Resulting kö (bil), FR-6 order | Places |
|---|---|---|---|
| 0 | POST platser ×2: `P1` bil 25000, `P2` bil 25000 | — | P1 ledig, P2 ledig |
| 1 | B joins anmald `2026-01-05`; A joins `2026-01-10`; C joins `2026-02-01` | B(01-05, id 1), A(01-10, id 2), C(02-01, id 3) | P1 ledig, P2 ledig |
| 2 | Erbjud P1 → 201 | head = B: B erbjuden(P1), A ko, C ko | P1 erbjuden, P2 ledig |
| 3 | tacka-nej P1 → 200 `rotated_till {ko_id: 2, unit_id: 7, beteckning: "2/1"}` | B's row (id 1) DELETED; rotate → A erbjuden(P1), C ko | P1 erbjuden |
| 4 | tacka-nej P1 → 200 `rotated_till {ko_id: 3, unit_id: 9, beteckning: "2/3"}` | A's row (id 2) deleted; rotate → C erbjuden(P1) | P1 erbjuden |
| 5 | accept P1 → 200 `status "kopplad"` | C kopplad(P1) — the row stays listed in GET kö with status `kopplad`, but nothing with status `ko` remains | P1 kopplad (C), P2 ledig |
| 6 | Erbjud P2 | 409 `"kön för den ytan är tom"` (no `ko` row left); P2 unchanged | P1 kopplad, P2 ledig |
| 7 | D joins anmald `2026-03-01` → 201 (row id 4); Erbjud P2 → 201 | C kopplad(P1), D erbjuden(P2) | P1 kopplad, P2 erbjuden |
| 8 | statistik `?as_of=2026-03-15` | bil: platser {antal_platser 2, kopplade 1, erbjudna 1, lediga 0, pct 50.0}; kö: {antal_i_ko 1 (D), max 14, medel 14.0}. mc: all zeros | — |
| 9 | DELETE plats P1 → 204 | C's kopplad row SURVIVES: status `ko`, plats_id null, `anmald_datum 2026-02-01`, id 3 → kö order now C(02-01), D(03-01, erbjuden); C is kö-head again | P2 erbjuden (P1 gone) |

**Derivation checks.** Step 1: `2026-01-05 < 2026-01-10 < 2026-02-01` → order B, A, C
(anmald_datum strictly increasing, so no id tie-break is exercised here — acceptance leg 4
covers ties). Step 3: rotation picks the first row with status `ko` in FR-6 order — that is
A (01-10), never the deleted B. Step 6: C is `kopplad`, not `ko`, so the offerable set is
empty → 409 with the TOM message (an empty offerable set and an empty queue share this
message; a not-ledig place is the other 409 — E2). Why D and not C joins in step 7: the
(unit_id, yta) uniqueness (FR-4) means C's single bil row is already `kopplad` — a C re-join
POST would be 409 (E1). Step 9 is FR-3: the kopplad row reverts to `ko` at its ORIGINAL
(anmald_datum, id) and re-heads the queue ahead of D (2026-02-01 < 2026-03-01). The FR-10
example JSON is exactly the step-8 posture. Acceptance legs 5, 12 and 10 re-derive steps
0–6, 8 and 9 respectively.

## Non-goals

- No bokföring integration: the register's `manadsavgift_ore` is reference data only — no
  transaction rows are created, read, matched or totalled by T10; the money views and
  `/api/transactions*` are byte-identical (PASS_TO_PASS).
- No invoice, reminder, e-post or notices (no "plats ledig"-mail ever); no board decision log.
- No bileregistrationsnummer, no visitord/parkeringstillstånd, no sensor/entry-hardware hooks.
- No automatic offer on place creation or deletion (offers are board-initiated, FR-7).
- No queue reordering UI, no admin override of (anmald_datum, id) order, no queue import.
- No changes to any existing endpoint contract, table, the door-gate or the demo write-guard
  — the new routes simply inherit both postures via `app/main.py` wiring.
- No FOREIGN KEY from the new tables to `units` (E5 pins the orphan semantics instead);
  no `ON DELETE CASCADE` anywhere in T10 storage.
- No multi-association support, no third yta-typ.

## Acceptance surface

HTTP level — pytest + `TestClient` on `app.main:app`, isolated `BOSTADSRATT_DB` per module,
clean seeded DB; units resolved by beteckning. All Swedish strings byte-exact.

1. Empty posture on a fresh seed: `GET /api/parkering/platser` and `GET …/ko` → 200
   `{"items": []}`; `GET …/statistik?as_of=2026-03-15` → the FR-10 zero-shape (both yta
   rows, all counts 0, pct/medel 0.0).
2. POST platser happy → 201 exact row (`status "ledig"`, öre integer). Duplicate `nummer`
   → 409 `"nummer P1 finns redan"`. `"  "` → 422 `"nummer får inte vara tomt"`; `"båt"` →
   422 `"yta måste vara bil eller mc"`; `-1` and `250.5` → 422 öre message.
3. Join happy → 201 FR-6 row (`status "ko"`). Unknown unit → 404 `"enheten finns inte"`.
   `"2026-13-45"` / `"20260105"` → 422 anmald message. Join same unit same yta twice → 409
   `"enheten finns redan i kön för den ytan"` (also after `erbjuden` and after `kopplad`);
   same unit OTHER yta → 201.
4. Kö order: joins dated `2026-02-01` (U2) then `2026-01-05` (U1) → GET lists U1 first;
   two rows dated `2026-01-05` → smaller row id first; `?yta=mc` shows only mc rows;
   `?yta=båt` → 422.
5. Worked-example chain: steps 0–6 as one test — offer targets head B (201 exact), B
   declines (200, `rotated_till` = A, B's row gone from GET), A declines (rotate to C),
   accept C (200 `"kopplad"`), Erbjud P2 → 409 `"kön för den ytan är tom"`; GET platser
   shows P1 `kopplad` with C's beteckning, P2 `ledig`.
6. Offer guards: unknown plats_id → 404 `"platsen finns inte"`; offer onto the already
   erbjuden place → 409 `"platsen är inte ledig"`; offer onto the kopplad place → same 409.
7. Accept guards: no active offer (fresh ledig place, then accept) → 404 `"inget erbjudande
   gäller för den platsen"`; accept twice on one place → second 404.
8. Decline to an empty queue: single-row queue, decline → 200 `"rotated_till": null`, place
   `"ledig"` in GET platser, row gone; accept after → 404.
9. Leave: DELETE a `ko` row → 204, gone from GET; DELETE a `kopplad` row → 204 and its
   place is `"ledig"`; DELETE a `erbjuden` row → 204 and its place is `"ledig"`; unknown id
   → 404 `"ko-posten finns inte"`.
10. Place deletion (worked-example step 8): DELETE the `kopplad` place → 204; the queue row
    SURVIVES with `status "ko"`, `plats_id` null, same `anmald_datum` and id → it reads as
    kö-head again; DELETE an `erbjuden` place → offer evaporates the same way; accept on the
    deleted place → 404; unknown place id → 404 `"platsen finns inte"`.
11. Unit deleted while `ko` (E5): `DELETE /api/units/{id}` → 204 (parking never enters the
    409 check); the kö row survives in GET with `"beteckning": null` (`unit_id` kept); it
    still counts in statistik and can be offered/accepted (accept still 200).
12. Statistik arithmetic (worked-example step 9 posture): exact FR-10 numbers incl.
    `belaggning_pct` 50.0, `vantetid_dagar_max` 14, `vantetid_dagar_medel` 14.0; `as_of`
    exactly on `anmald_datum` → counted, 0 days; `as_of` one day earlier → `antal_i_ko` 0,
    max 0, medel 0.0; malformed `as_of` → 422 as_of message; default (no `as_of`) → 200.
13. Persistence: after chain of 5, a NEW TestClient on the same DB file → same GETs.
    `POST /api/seed/reset` → platser `[]`, kö `[]`, statistik zero-shape.
14. Money exactness: create place with `manadsavgift_ore` 25050 → GET/statistik echo the
    integer 25050 (no float, no rounding).
15. SPA content legs (served statics): `GET /js/router.js` contains route hash `parkering`
    with label `Parkeringsplatser och kö` AND the seven existing hashes/labels unchanged;
    `GET /js/views/parkering.js` contains verbatim every FR-12 string listed. Optional
    browser pass: tab renders at `#/parkering`, kö head-first, 375px, error banner shows a
    Swedish 409 text.

## Edge cases and error behavior

- **E1 — re-join is 409, never idempotent 200** (FR-4): a double-clicked form must not
  silently hold a second queue seat. Re-join after `DELETE` (left the queue) is a fresh
  normal join (new tail position).
- **E2 — no free place, no offer**: every path where no ledig place exists is FR-7's 409
  `"platsen är inte ledig"`; an offerable-queue-empty case is the OTHER 409
  `"kön för den ytan är tom"`. Failed offers change nothing in the DB.
- **E3 — offer evaporates with its place**: after FR-3 deletes an offered place, accept and
  tacka-nej on it are 404; the freed unit is back in the queue at its original position.
- **E4 — decline deletes the waiting row** (FR-9): rotation never revisits a decliner.
  `rotated_till` null is a success (200), not an error.
- **E5 — unit deleted while in kö**: pinned reading — the queue row SURVIVES (no FK, no
  cascade, no 409 change to the existing delete): it reads with `beteckning: null`, counts
  in stats, and remains offerable/acceptable (beteckning stays null through accept). The
  honest board path is `Lämna kön` first; the surviving row is the safety net, so the API
  never 500s on a deleted unit.
- **E6 — one place per unit per yta**: (unit, yta) uniqueness makes `kopplad`-on-bil +
  join-mc legal and `kopplad`-on-bil + re-join-bil a 409.
- **E7 — as_of is a lens, not history**: rows join the count iff `anmald_datum <= as_of`;
  waiting days are plain whole-day ISO differences (same day = 0). Beläggning always uses
  the CURRENT place/row set (dates filter only the kö side).
- **E8 — malformed input**: non-ISO/real dates, `yta` outside {bil, mc}, öre non-integer or
  negative, blank `nummer` → the pinned 422 Swedish strings (query/body). Non-integer PATH
  ids → FastAPI default validation body; recorded, no leg pins it.
- **E9 — reset under parking data**: `/api/seed/reset` wipes the two new tables too (FR-11);
  its existing 403-under-`PUBLISH_MODE` posture is unchanged.

## Definition of PASS_TO_PASS

Studied before writing this ticket (read-only, clone HEAD `9a9402f`): `README.md`,
`docs/ARCHITECTURE.md`, `app/db.py`, `app/main.py`, `app/server.py`, `app/r_units.py`,
`app/r_tx.py`, `app/r_import.py`, `web/index.html`, `web/js/router.js`, `web/js/ui.js`,
`web/js/api.js`, and the existing test files `tests/conftest.py`, `tests/test_api.py`,
`tests/test_cache_headers.py`, `tests/test_demo_guard.py`, `tests/test_door.py`,
`tests/test_granskning.py`, `tests/test_kalkyl.py`, `tests/test_kalkyl_seed.py`,
`tests/test_publish_gate.py`.

Required green after the change, with NO modification to the listed existing test files:

1. `python -m pytest tests/ -q` — every existing test file above passes (T10 tests may be
   ADDED as new files only).
2. Every existing route keeps its documented `docs/ARCHITECTURE.md` contract: `/api/units`
   CRUD (incl. the DELETE 409 rule — parking rows never enter it), `/api/members`,
   `/api/rights`, `/api/transactions` CRUD + filters + `/bulk-avgift`, `/api/kalkyl`,
   `/api/granskning`, `/api/redovisning/*`, `/api/bokslut`, `/api/import/transactions.csv`,
   `/api/assumptions`, `/api/seed/reset` (extended only by the FR-11 wipe).
3. Door-gate (armed and open postures) and demo write-guard behavior unchanged; the new
   `/api/parkering/*` routes respect both via the existing wiring.
4. The seven existing SPA tabs keep exact labels, hashes and order; `ui.js`/`api.js`/
   `years.js` helpers stay reusable as-is (reuse, do not fork).
5. `docs/ARCHITECTURE.md` is EXTENDED (new router row + new API rows); a rewrite of existing
   pinned rows is not.

## Data and seed hooks

- **Seed dataset UNCHANGED** — the new tables start EMPTY on a fresh seed (leg 1). Build all
  T10 data through the API itself.
- **Reference DDL** (storage is free per the intro; these constraints are behavioral pins —
  the two CHECK enums and the UNIQUE index are exactly what FR-2/FR-4's 409/422 rows
  enforce, and NO REFERENCES clause is load-bearing for E5):

```sql
CREATE TABLE IF NOT EXISTS parking_places (
  id INTEGER PRIMARY KEY,
  nummer TEXT NOT NULL UNIQUE,
  yta TEXT NOT NULL CHECK (yta IN ('bil','mc')),
  manadsavgift_ore INTEGER NOT NULL CHECK (manadsavgift_ore >= 0)
);
CREATE TABLE IF NOT EXISTS parking_queue (
  id INTEGER PRIMARY KEY,
  unit_id INTEGER NOT NULL,                -- NO REFERENCES: E5 pins survival, not cascade
  yta TEXT NOT NULL CHECK (yta IN ('bil','mc')),
  anmald_datum TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'ko' CHECK (status IN ('ko','erbjuden','kopplad')),
  plats_id INTEGER                          -- NO REFERENCES: FR-3 pins survival, not cascade
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_parking_queue_unit_yta
  ON parking_queue(unit_id, yta);
```

- Determinism hooks: `as_of` (FR-10) for all time-dependent stats — acceptance legs always
  pass it; `anmald_datum` is caller-supplied, so queue order needs no clock patching either.
  Only FR-10's default `as_of` touches the clock, and no leg pins its value.
- Isolation hooks are the existing ones: `BOSTADSRATT_DB` scratch file per module, the
  conftest collection posture, `POST /api/seed/reset` (plus the FR-11 wipe).
- New module: `app/r_parkering.py` (one new router, included from `app/main.py`); SPA module
  `web/js/views/parkering.js`; nothing else in `app/` or `web/` changes except the FR-11
  wipe and FR-13 docs.

## Absence-proof

Feature terms do not exist in the app repo before this task. Run 2026-12-18 from
`/home/claudecode/bostadsratt` (clone HEAD `9a9402f`, clean tree); `git grep` exit 1 with no
output IS the empty result. Executed — every one of the following printed no file:

```
$ git grep -il parkering          (zero)
$ git grep -il parkeringsplatser  (zero)
$ git grep -il platser            (zero)
$ git grep -il erbjudande         (zero)
$ git grep -il väntetid           (zero)
$ git grep -il beläggning         (zero)
$ git grep -il manadsavgift       (zero)
$ git grep -inw ko                (zero — ascii "ko" appears nowhere)
$ git grep -inw kö                (zero — whole word)
```

Recorded honestly (same run, NOT part of the proof): case-insensitive substring `kö` hits 6
lines of unrelated Swedish verb forms (`Köra`/`körs`/`Påkörd` in README.md, app/main.py,
docs/ARCHITECTURE.md, tests/test_api.py, web/js/api.js, web/js/router.js) — hence the
whole-word criterion above. And `kopplad` already exists once in `web/js/views/medlemmar.js`
(existing UI copy); T10 deliberately reuses that word for its link status, so it is NOT
claimed as an absent term. Orchestrator pre-screen (F12) confirmed the same zero-hits at the
same commit; the outputs above are this ticket's own re-verification.
