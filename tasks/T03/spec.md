# T03 — Automatisk betalningsavstämning (payment matching for fee income)

Task ticket for the BRF Syrsan admin app: FastAPI + SQLite backend in `app/`, vanilla
ES-module SPA in `web/`, pytest suite in `tests/`. This ticket EXTENDS the existing app.
Nothing that exists today (CSV import, transactions CRUD, bulk-avgift booking, the nav
router, the demo seed) is re-specified here — T03 builds on exactly those surfaces and
leaves them untouched. Length note: this document is the full acceptance contract for
one task; every FR below is checkable by pytest / HTTP / rendered-UI check without
human judgment.

## User story

Som kassör i BRF Syrsan bokför jag varje månads avgifter för alla 36 lägenheter med
ett enda knapptryck (befintlig bulk-avgiftsbokning). Varje månad laddar jag sedan upp
bankens transaktionslista som CSV via den befintliga importen. Idag måste jag med ögat
jämföra vilka inbetalningar som kommit mot vilka avgifter som är bokförda, lägenhet för
lägenhet. Jag vill att appen själv matchar de importerade inbetalningarna mot de
bokförda avgifterna — månad för månad, lägenhet för lägenhet — så att jag i en vy ser
vilka lägenheter som är **"Matchad"** och vilka som är **"Ej matchad"**, och manuellt
kan koppla en inbetalning som appen inte kan placera med säkerhet.

## Functional requirements

The data model already distinguishes the two kinds of `avgift` inflow rows, and T03
uses exactly that distinction (the existing `transactions` table, the existing
`kategori` value `avgift`, the existing nullable `unit_id`):

- a **booked fee** is an `avgift` inflow that carries the unit (`unit_id` set) —
  created by the existing `POST /api/transactions/bulk-avgift` or by the demo seed.
  It IS the expected monthly fee income for that unit and calendar month.
- a **deposit** is an imported `avgift` inflow without a unit (`unit_id` is null) —
  money that arrived in the bank. Linking never edits the transaction row itself;
  the existing transaction CRUD contract is unaffected.

### FR-1 — Import stays the entry point, deposits arise from it
The existing `POST /api/import/transactions.csv` keeps its exact contract (multipart
upload, response `{"imported", "skipped"}`, per-row skip reasons, rows without a unit
column import with `unit_id` null). Every imported `avgift` inflow row that ends up
without a unit is a deposit and is a subject for matching. No new column and no new
import endpoint.

### FR-2 — Expected income is the existing booking, read-only
For a month `manad` and a unit, the expected fee is that unit's `avgift` inflow booked
in that calendar month (see the distinction above). T03 introduces no second booking
path and never re-books fees from the bank import.

### FR-3 — GET /api/reconciliation
`GET /api/reconciliation?manad=YYYY-MM` returns, for every unit (sorted by ascending
unit id):

```json
{
  "manad": "2024-06",
  "enheter": [
    {"unit_id": 1, "beteckning": "1/1", "efternamn": "Lindqvist",
     "forvantad_belopp": 1280.0, "status": "matchad",
     "transaktion_id": 901, "kalla": "automatisk", "inbetalt_belopp": 1280.0},
    {"unit_id": 2, "beteckning": "1/2", "efternamn": "Nilsson",
     "forvantad_belopp": 2000.0, "status": "ej matchad",
     "transaktion_id": null, "kalla": null, "inbetalt_belopp": null}
  ],
  "obundna_transaktioner": [ /* existing transaction rows, (datum, id) order */ ],
  "sammanfattning": {"antal_matchade": 1, "antal_ej_matchade": 35,
                     "forvantad_summa_kr": 96000.0, "matchad_summa_kr": 1280.0}
}
```

`status` is exactly `"matchad"` or `"ej matchad"`; `kalla` is exactly `"automatisk"`,
`"manuell"` or null. `efternamn` is the surname of the member who currently holds the
right to the unit (null if none). `forvantad_belopp` is null for a unit with no booked
fee that month (status then `"ej matchad"`). `obundna_transaktioner` lists every
deposit with no link, ordered `(datum, id)` like `GET /api/transactions`.
`matchad_summa_kr` = sum of linked deposit amounts. `manad` is REQUIRED and must be
exactly `YYYY-MM` — a bare month number is NOT accepted here (unlike the transactions
filter) and any other value returns 422 with a Swedish message.

### FR-4 — The automatic matching rule (fixed)
A deposit is automatically matched to a unit's booked fee for `manad` when ALL of:
(a) the deposit's `datum` calendar month equals `manad` (the `YYYY-MM` prefix);
(b) `|deposit belopp − forvantad_belopp| ≤ 1.00` (kr, inclusive — 1.00 exactly matches);
(c) the deposit's `beskrivning` contains a token for that unit: the unit designation
(`beteckning`, e.g. `"1/1"`), or the surname of the unit's current rights holder.
Token matching is case-insensitive with Swedish å/ä/ö folded; a designation token must
not be adjacent to a digit on either side (so `"1/1"` never matches inside `"11/1"` or
`"1/12"`); a surname token must be delimited by start/end or non-letter characters.
A deposit with no or empty `beskrivning` can never satisfy (c).

### FR-5 — Precedence, deterministic and total
When one deposit could match several booked fees: an exact amount match wins over a
tolerance-only match; then a designation token wins over a surname token; then the
token appearing leftmost in `beskrivning`; then the smaller unit id. When two deposits
could match the same booked fee: the earlier `datum` wins, then the smaller
transaction id. The full set of matches is computed in one pass — the result never
depends on evaluation order.

### FR-6 — One-to-one, no double-link
A deposit holds at most one link and a booked fee is covered by at most one deposit.
A deposit carrying a manual link is excluded from the automatic pass. A booked fee
that already holds any link is never auto-matched again. Deposits left without a link
appear in `obundna_transaktioner`.

### FR-7 — POST /api/reconciliation/link (manual link)
`POST /api/reconciliation/link` body `{"transaktion_id": <int>, "unit_id": <int>,
"manad": "YYYY-MM"}`. Success → 201
`{"ok": true, "lank": {"transaktion_id": …, "unit_id": …, "manad": "…", "kalla": "manuell"}}`.
The board's judgment outranks the amount: a manual link is accepted whatever the
amount (this is how a partial payment or a mis-described payment is handled).
Conditions and failures: unknown `transaktion_id` → 404 `"transaktionen finns inte"`;
unknown `unit_id` → 404 `"enheten finns inte"`; malformed `manad` → 422
`"manad måste vara YYYY-MM"`; the transaction is not a deposit (not an `avgift` inflow
without unit) → 422 `"endast inbetalningar utan kopplad lägenhet kan länkas"`; the
unit+month has no booked fee → 422 `"ingen avgift är bokförd för enheten den månaden"`;
the deposit already holds a link → 409 `"transaktionen är redan länkad"`; the booked
fee already holds a link → 409 `"avgiften är redan matchad för den enheten och månaden"`.

### FR-8 — DELETE /api/reconciliation/link/{transaktion_id} (unlink)
Manual link → 204, and the next GET shows the unit `"ej matchad"` again with the
deposit back in `obundna_transaktioner`. Link with `kalla` `"automatisk"` → 409
`"automatisk matchning kan inte avlänkas — justera eller radera inbetalningen under
Ekonomi"`. No link on that transaction → 404 `"transaktionen är inte länkad"`.

### FR-9 — Recalculation and persistence
Every `GET /api/reconciliation` recomputes the automatic pass from current data, so
fresh imports, transaction edits and deletes are reflected immediately; deleting a
linked deposit (existing transaction CRUD) leaves no dangling link in the response.
Manual links persist across reads and app restarts. The existing dev-only
`POST /api/seed/reset` keeps its contract and also clears manual links — after a reset
reconciliation shows only the seeded demo posture.

### FR-10 — New SPA view "Bokslut och betalningsstatus"
A nav tab labelled exactly **"Bokslut och betalningsstatus"** is added to the existing
hash-router nav (same mechanism as the "Granskning" tab), hash `#/betalningsstatus`.
The view follows DESIGN.md (skeleton while loading, `.empty-state`, 375px, money
right-aligned, status badges). It contains: a month selector inside the view (default:
latest month with booked fees in the globally selected year, else January of that
year); a per-unit table — Lägenhet (beteckning), Förväntad avgift (`—` when null),
Status badge **"Matchad"** / **"Ej matchad"**, source label "Automatisk"/"Manuell",
Inbetalt belopp; a summary row with the match counts; and a section
**"Inbetalningar utan koppling"** listing `obundna_transaktioner` (datum, belopp,
beskrivning). An empty month renders an `.empty-state` (title
"Bokslutsunderlag saknas", body naming the month).

### FR-11 — Link actions in the view
Each "Ej matchad" row exposes a **"Länka"** action opening a picker of the
unconnected deposits; on success the row's badge becomes "Matchad" with source
"Manuell" without a page reload. A manually matched row exposes **"Avlänka"**; a 409
from the API surfaces its Swedish message in the standard error banner (raw JSON is
never shown, per the existing api.js discipline). No "Avlänka" button is offered on
automatically matched rows.

### FR-12 — Docs stay true
`docs/ARCHITECTURE.md` gains the two new endpoints in its pinned API table; no other
documented contract changes.

## Non-goals

- No changes to the existing import endpoint, transactions CRUD or bulk-avgift —
  their response shapes, status codes and Swedish messages stay byte-identical.
- No bank API integration and no automatic fetching — the CSV upload remains the only
  way data enters.
- No reminders, invoices, e-faktura or member notifications.
- No new auth or access layer — the existing door-gate and demo-write-guard postures
  apply to the new endpoints unchanged.
- No installment/partial-amount tracking model: a partial payment is a manual-link
  decision, not a new money concept.
- How the manual link is persisted is the implementer's choice; only FR-9's observable
  persistence behavior is contractual.

## Acceptance surface

HTTP level (pytest + `TestClient` on `app.main:app`, isolated `BOSTADSRATT_DB` under
`.tmp/` per the existing `tests/test_api.py` posture), each assertable from a clean
seeded DB:

1. Seeded posture: `GET /api/reconciliation?manad=2024-06` → 200; 36 `enheter`; every
   `forvantad_belopp` set (unit 1/1 → 1280.0); all `"ej matchad"`;
   `obundna_transaktioner` empty; `sammanfattning.antal_matchade` 0;
   `forvantad_summa_kr` 96000.0.
2. Auto match by designation: import CSV row `2024-06-05,1280.00,inflow,avgift,"Inbetalning 1/1",,BG-1`
   → GET shows unit 1/1 `"matchad"`, `kalla` `"automatisk"`, `inbetalt_belopp` 1280.0;
   `antal_matchade` 1.
3. Tolerance boundary (±1.00 inclusive): amount 1279.00 for 2024-07 unit 1/1 → matchad;
   amount 1278.99 for 2024-08 unit 1/1 → ej matchad + present in `obundna_transaktioner`.
4. Surname token: `2024-09-10,1280.00,inflow,avgift,"Inbetalning Lindqvist"` → unit 1/1
   matchad. Negative: `"avgift 11/1"` and `"avgift 1/12"` (1280.00, 2024-10) do NOT
   match unit 1/1.
5. Precedence: 2024-11 deposit 3520.00 `"Återkopiering 1/5 6/6"` (units 1/5 and 6/6
   both 88 m², both expected 3520.00) → links to 1/5 (leftmost designation token);
   6/6 stays ej matchad.
6. Two deposits for one fee: earlier `datum` wins; the loser appears in
   `obundna_transaktioner`; the fee shows exactly one link.
7. Manual link: book `POST /api/transactions/bulk-avgift {"manad":"2026-01","pris_per_m2":43}`;
   import a 1000.00 deposit without token; `POST /api/reconciliation/link` for unit 1/2
   → 201 `kalla` `"manuell"` → GET 2026-01: unit 1/2 matchad. Repeat the same POST →
   409. Link an unknown transaction → 404; `manad` `"2024-13"` → 422; link a booked fee
   (not a deposit) → 422; link before booking for 2027-01 → 422.
8. Unlink: DELETE the manual link → 204 → GET shows ej matchad + deposit back in the
   unmatched list; DELETE an automatic link → 409; DELETE an unlinked transaction → 404.
9. Month validation: `GET …?manad=2024-13` → 422; `GET …?manad=6` → 422;
   `GET …` without `manad` → 422.
10. Empty month: `GET …?manad=2027-02` → 200 with 36 units all `"ej matchad"`,
    `forvantad_belopp` null, `obundna_transaktioner` `[]`, totals 0.
11. CSV without a `beskrivning` column imports exactly as today; its deposits never
    auto-match and stay in the unmatched list until linked manually.
12. `POST /api/seed/reset` after a manual link → GET shows no `"manuell"` anywhere.

Rendered-UI level (browser-rendered check the suite can run headlessly): the nav shows
the tab "Bokslut och betalningsstatus"; `#/betalningsstatus` renders the table with
badges "Matchad"/"Ej matchad" and a "Länka" action on an unmatched row; completing the
link flips that badge without reload; an empty month shows the empty-state; all seven
existing tabs remain present and reachable.

## Edge cases and error behavior

- **E1 — one deposit, two units' tokens, both amount-correct** (acceptance item 5):
  precedence FR-5 resolves to exactly one link; no ambiguity, no second link.
- **E2 — partial payment**: amount below `forvantad_belopp − 1.00` never auto-matches;
  it stays visible in "Inbetalningar utan koppling" until the board links it manually
  (FR-7 accepts any amount) or edits the row under Ekonomi.
- **E3 — double-link attempt → 409**: re-linking an already-linked deposit → 409
  `"transaktionen är redan länkad"`; linking another deposit onto an already-covered
  booked fee → 409 `"avgiften är redan matchad för den enheten och månaden"`.
- **E4 — unlink semantics**: manual link → 204, unit returns to "Ej matchad", the
  deposit reappears unmatched; the automatic pass cannot silently re-create the link
  for a pair only manual linking could produce (such a pair would already have been
  auto-matched).
- **E5 — unlink of an automatic link → 409** with the Swedish reason (FR-8); the way
  to break an automatic match is to edit or delete the deposit through the existing
  Ekonomi view; deleting the deposit leaves no dangling link in any response.
- **E6 — empty month**: valid `YYYY-MM` with no fees and no deposits → 200 with the
  full 36-unit roster (state, not error); malformed or bare-number `manad` → 422.
- **E7 — CSV without the description column**: import semantics unchanged (rows book
  with `beskrivning` null); such deposits can never satisfy token rule FR-4(c) — the
  manual link is their only path.
- **E8 — digit-adjacent tokens**: `"11/1"` and `"1/12"` must not match designation
  `"1/1"`; the boundary rule in FR-4(c) is the contract.

## Definition of PASS_TO_PASS

The suite the task studied must pass unchanged, files and assertions intact:
`tests/test_api.py`, `tests/test_cache_headers.py`, `tests/test_demo_guard.py`,
`tests/test_door.py`, `tests/test_granskning.py`, `tests/test_kalkyl.py`,
`tests/test_kalkyl_seed.py`, `tests/test_publish_gate.py` (with `tests/conftest.py`
posture preserved). Existing routes unchanged: app boots; `/api/units`,
`/api/transactions`, `/api/transactions/bulk-avgift`, `/api/import/transactions.csv`
respond exactly as today (response shapes, status codes, Swedish messages); all seven
existing nav views render and stay reachable via the tab row.

## Data and seed hooks

- The demo seed (already present, untouched) provides: 36 units `beteckning "v/i"`
  (våning/vinda 1–6 × 1–6), member surnames including Lindqvist (1/1), Nilsson (1/2),
  Persson (1/6); booked fees `avgift` for every unit for 2023–2025 at 37/40/43 kr/m²
  per month, `beskrivning "Avgift YYYY-MM (demo)"`, `unit_id` set — so a seeded month
  has 0 deposits and reads as all "ej matchad": the natural starting assertion.
  Areas: unit 1/1 = 32 m², 1/2 = 50 m², 1/5 = 88 m², 6/6 = 88 m² → 2024 fees
  1280.0 / 2000.0 / 3520.0 / 3520.0 kr.
- No fee is booked for 2026+ in the seed; scenarios that need a fresh month book it
  with the existing `POST /api/transactions/bulk-avgift`
  (`{"manad":"2026-01","pris_per_m2":43}`).
- Deposits are constructed with the existing import endpoint; header
  `datum,belopp,riktning,kategori,beskrivning,enhet,referens`, the `enhet` column left
  empty. Example used above: `2024-06-05,1280.00,inflow,avgift,"Inbetalning 1/1",,BG-1`.
- Tests isolate via `BOSTADSRATT_DB` (fresh file under `.tmp/`, the existing
  `tests/test_api.py` pattern); the dev-only `POST /api/seed/reset` restores the seed.

## Absence-proof

None of the feature's terms exists in the repo before this task. Run from the repo
root (`bostadsratt-a`); `git grep` exits 1 when nothing matches, which IS the empty
result. Executed 2026-12-16 — every command's output is empty:

```
$ git grep -il reconciliation
(no output; exit 1 — zero hits)

$ git grep -il matchning
(no output; exit 1 — zero hits)

$ git grep -il automatch
(no output; exit 1 — zero hits)

$ git grep -il automatchning
(no output; exit 1 — zero hits)

$ git grep -il rekonciliering
(no output; exit 1 — zero hits)

$ git grep -il betalningsstatus
(no output; exit 1 — zero hits)
```

## Amendments (pre-freeze)

Oracle-screen MC 13495. Append-only: nothing above this line changes. These
clauses pin EXISTING-app facts the blind oracle author cannot see; each was
VERIFIED by freeze-time read of the reference clone at HEAD 9a9402f and is
applicable to any implementation preserving the existing surfaces (they are
Non-goals-protected: "their response shapes, status codes and Swedish
messages stay byte-identical").

1. **Upload field name (FR-1).** The CSV is uploaded to
   `POST /api/import/transactions.csv` as the multipart part named exactly
   `file` (VERIFIED: `app/r_import.py`, `async def import_csv(file:
   UploadFile)`). `POST /api/seed/reset` exists and is the dev-only seed hook
   (403 only under `PUBLISH_MODE=1`, which the sealed harness does not set).
2. **GET /api/transactions row keys (FR-3/PASS_TO_PASS).** Transaction rows
   returned by the existing list endpoint carry exactly the `transactions`
   table columns `id, datum, belopp, riktning, kategori, beskrivning,
   unit_id, referens` (VERIFIED: `app/db.py` CREATE TABLE transactions; the
   list is a SELECT * passthrough). These are the key names the sealed suite
   reads on existing-app rows and inside `obundna_transaktioner`.
3. **(datum, id) direction (FR-3).** The "like `GET /api/transactions`"
   ordering clause is ASCENDING: `ORDER BY datum, id` — datum ascending, ties
   by id ascending (VERIFIED: `app/r_tx.py` `list_tx`). `obundna_transaktioner`
   follows the same direction.
4. **Existing tab labels (PASS_TO_PASS / Rendered-UI).** The existing
   hash-router nav has exactly seven tabs, labels verbatim (VERIFIED:
   `web/js/router.js` routes array): **Översikt, Lägenheter, Medlemmar,
   Ekonomi, Kalkyl, Granskning, Årsredovisning**. The sealed suite asserts all
   seven in the SPA module graph reachable from the served page; this makes
   the "all seven existing tabs remain present and reachable" acceptance row
   provable without a browser.
5. **SPA shape (FR-10 crawler rule).** The existing SPA is served from
   `web/`: `index.html` loads `./js/router.js` (a RELATIVE module src), and
   views are one ES module per view under `web/js/views/`. The sealed SPA leg
   therefore BFS-discovers the import graph from the served page (script srcs
   and `from`/`import()` specifiers, urljoin-resolved, capped) instead of
   stopping at depth 1 — no path guessing.
6. **Seeded units without a rights holder (FR-3).** The demo seed grants
   rights to exactly 10 members covering units 1/1–1/6 and 2/1–2/4; the other
   26 of 36 units (including 6/6) have no holder, so their `efternamn` is
   null (VERIFIED: `app/db.py` seed: `rights` rows only for those ten). The
   sealed suite asserts `efternamn is None` on 6/6.
7. **Swedish å/ä/ö fold exercise limit (FR-4).** The seeded surname roster is
   Lindqvist, Nilsson, Johansson, Eriksson, Andersson, Persson, Svensson,
   Gustafsson, Olsson, Larsson — no diacritic surname exists (VERIFIED:
   `app/db.py` `_SEED_MEMBERS`; the seed is Non-goals-untouched). The
   upper-case surname leg therefore exercises the fold with the
   spec-pinned "LINDQVIST"; implementations that fold ASCII-only satisfy
   every reachable leg, and the non-ASCII half of FR-4's fold clause stays
   reading-pinned only — recorded, not silently claimed as covered.
8. **Boot contract source note (P4).** `cwd=app`, `python app/server.py` and
   env `PORT` are FREEZE-TIME app-inspection pins (an `app/server.py` dev
   runner exists at the clone); the spec body itself pins only pytest-level
   behavior and `BOSTADSRATT_DB`. The sealed conftest docstring labels which
   pin comes from where.
9. **Known freeze-level gaps (recorded, not amendable here).** FR-12's "no
   other documented contract changes" half is diff-level and unverifiable by
   a black-box leg; FR-5's first precedence key (exact-over-tolerance) is
   unreachable through the documented data hooks per clarification Q1. Both
   are stated in the suite docstrings so no reader takes the covered subset
   as full coverage.
