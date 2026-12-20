"""T03 sealed acceptance — FR-8 unlink, FR-9 recalculation/persistence, the
FR-10 SPA pinned-string rule, and the PASS_TO_PASS smoke rows. Live HTTP
only. SPA check (T04-suite pattern, MC 13495 fix): BFS the module graph
REACHABLE from GET / — index.html, its <script src>s and their same-origin
ES-module `from`/`import()` edges, urljoin-resolved, capped at depth 6 and
40 files — and require every spec-pinned verbatim string plus the spec-pinned
hash route string in the concatenation. Paths are DISCOVERED from the served
page, never guessed from the filesystem, so module-per-view layouts (the
existing web/js/views/ shape) pass. Relative script srcs (the existing index
serves `./js/router.js`) are handled via urljoin; only a differing netloc is
external, and externals are never contacted (127.0.0.1-only harness rule)."""
import re
from urllib.parse import urljoin, urlparse

import requests
from conftest import DOOR_COOKIE, DOOR_TOKEN  # door-armed static reads (green leg 2026-12-17)

# Exact verbatim list named by FR-10/FR-11 of the spec (extended per the
# MC 13495 rendered-UI row: the FR-10 table/source labels).
PINNED_SPA_STRINGS = [
    "Bokslut och betalningsstatus",
    "Matchad",
    "Ej matchad",
    "Länka",
    "Avlänka",
    "Inbetalningar utan koppling",
    # FR-10 also pins the empty-state title verbatim:
    "Bokslutsunderlag saknas",
    # FR-10 per-unit table columns and source labels (amendment-pinned):
    "Automatisk",
    "Manuell",
    "Lägenhet",
    "Förväntad avgift",
    "Inbetalt belopp",
]

# The seven existing tab labels, enumerated verbatim in the spec amendments
# from the existing router (web/js/router.js routes array at HEAD 9a9402f).
# PASS_TO_PASS: "all seven existing nav views render and stay reachable via
# the tab row" — the labels must remain in the reachable SPA blob.
EXISTING_TAB_LABELS = [
    "Översikt",
    "Lägenheter",
    "Medlemmar",
    "Ekonomi",
    "Kalkyl",
    "Granskning",
    "Årsredovisning",
]

_SCRIPT_SRC = re.compile(r"""<script[^>]*\bsrc\s*=\s*['"]([^'"]+)['"]""", re.I)
_MODULE_REF = re.compile(r"""(?:from\s+|import\s*\(\s*|import\s+)['"]([^'"]+)['"]""")
_MODULE_EXTS = (".js", ".mjs")
_MAX_DEPTH = 6
_MAX_FILES = 40


def _origin(url):
    p = urlparse(url)
    return (p.scheme, p.netloc)


def _reachable_js(base):
    """Concatenated text of GET / plus every same-origin module reachable from
    it via script-src / import / import() edges (no path guessing). Every
    discovered .js/.mjs file must be served (200). Caps: depth 6, 40 files."""
    index = requests.get(base + "/", timeout=15, cookies={DOOR_COOKIE: DOOR_TOKEN})
    assert index.status_code == 200, "GET / -> %s" % index.status_code
    parts = [index.text]
    base_origin = _origin(base)
    seen = set()
    queue = []

    def enqueue(ref, importer, depth):
        cand = urljoin(importer, ref).split("?")[0].split("#")[0]
        if not cand.endswith(_MODULE_EXTS) or _origin(cand) != base_origin:
            return
        if cand in seen or depth > _MAX_DEPTH or len(seen) >= _MAX_FILES:
            return
        seen.add(cand)
        queue.append((cand, depth))

    for src in _SCRIPT_SRC.findall(index.text):
        # MC 13495 false-red row: urljoin, so a relative src ("app.js",
        # "./app.js") is same-origin, exactly as the browser resolves it.
        cand = urljoin(base + "/", src)
        if _origin(cand) != base_origin:
            assert "127.0.0.1" in cand or "localhost" in cand, (
                "unexpected external script src in index: %r" % src)
            cand = cand.replace("localhost", "127.0.0.1")
        if cand not in seen and len(seen) < _MAX_FILES:
            seen.add(cand)
            queue.append((cand, 1))

    while queue:
        url, depth = queue.pop(0)
        resp = requests.get(url, timeout=15, cookies={DOOR_COOKIE: DOOR_TOKEN})
        assert resp.status_code == 200, (
            "script/module discovered from the served page was not served: "
            "%s -> %s" % (url, resp.status_code))
        parts.append(resp.text)
        if depth < _MAX_DEPTH:
            for ref in _MODULE_REF.findall(resp.text):
                enqueue(ref, url, depth + 1)
    return "\n".join(parts), len(seen)


def test_fr8_unlink_manual_204_roundtrip(api):
    """Covers FR-8. Manual link -> DELETE -> 204; the next GET shows the unit
    "ej matchad" again with the deposit back in obundna_transaktioner."""
    tid, uid = api.booked_2026_01_deposit_and_unit()
    assert api.link(tid, uid, "2026-01").status_code == 201
    r = api.unlink(tid)
    assert r.status_code == 204, "unlinked manual link must 204, got %s" % r.status_code
    row = api.unit_row("2026-01", "1/2")
    assert row["status"] == "ej matchad", "E4: unit must return to ej matchad: %r" % (row,)
    assert row["kalla"] is None and row["transaktion_id"] is None
    assert tid in api.obundna_ids("2026-01"), (
        "FR-8: the deposit must reappear in obundna_transaktioner")


def test_fr8_unlink_automatic_409(api):
    """Covers FR-8 / E5. DELETE a link with kalla "automatisk" -> 409 with the
    pinned Swedish reason."""
    api.upload_ok('2024-06-05,1280.00,inflow,avgift,"Inbetalning 1/1",,BG-1')
    row = api.unit_row("2024-06", "1/1")
    assert row["status"] == "matchad" and row["kalla"] == "automatisk"
    r = api.unlink(row["transaktion_id"])
    assert r.status_code == 409, "auto link must not unlink, got %s" % r.status_code
    assert "automatisk matchning kan inte avlänkas" in r.text, (
        "FR-8 pins the Swedish reason; got %r" % r.text[:200])


def test_fr8_unlink_not_linked_404(api):
    """Covers FR-8. DELETE with no link on that transaction -> 404
    "transaktionen är inte länkad"."""
    api.upload_ok("2024-06-06,424.00,inflow,avgift,lapp,,B4")
    dep = api.single_obundna("2024-06")
    r = api.unlink(dep["id"])
    assert r.status_code == 404, "unlinked deposit must 404, got %s" % r.status_code
    assert "transaktionen är inte länkad" in r.text


def test_fr9_recalculation_after_deposit_delete(api):
    """Covers FR-9. Every GET recomputes from current data: deleting a linked
    deposit through the existing transaction CRUD leaves no dangling link —
    the unit is "ej matchad" again and the id is gone from every list."""
    api.upload_ok('2024-06-05,1280.00,inflow,avgift,"Inbetalning 1/1",,BG-1')
    row = api.unit_row("2024-06", "1/1")
    assert row["status"] == "matchad"
    tid = row["transaktion_id"]
    r = api.delete("/api/transactions/%s" % tid)
    assert r.status_code < 300, (
        "existing transaction CRUD delete must succeed; got %s %s"
        % (r.status_code, r.text[:200]))
    row = api.unit_row("2024-06", "1/1")
    assert row["status"] == "ej matchad", (
        "FR-9: after deleting the linked deposit the unit is ej matchad again: %r" % (row,))
    assert row["transaktion_id"] is None and row["kalla"] is None
    j = api.recon_ok("2024-06")
    assert tid not in [t["id"] for t in j["obundna_transaktioner"]], (
        "no dangling link in any response")
    assert j["sammanfattning"]["antal_matchade"] == 0


def test_fr9_manual_link_persists_until_seed_reset(api):
    """Covers FR-9 / acceptance item 12. Manual links persist across reads
    (two consecutive GETs), across an APP RESTART (MC 13495 P2: terminate and
    respawn with the same WFAB_DB — a module-level dict dies here), and after
    POST /api/seed/reset the reconciliation shows no "manuell" anywhere and
    the 2026 roster is back to the pure seeded posture (no booked fees 2026+,
    all "ej matchad")."""
    tid, uid = api.booked_2026_01_deposit_and_unit()
    assert api.link(tid, uid, "2026-01").status_code == 201
    for _ in range(2):
        row = api.unit_row("2026-01", "1/2")
        assert row["status"] == "matchad" and row["kalla"] == "manuell", (
            "manual links persist across reads: %r" % (row,))
    api.restart()
    row = api.unit_row("2026-01", "1/2")
    assert row["status"] == "matchad" and row["kalla"] == "manuell", (
        "FR-9 pins manual-link persistence across APP RESTARTS (same DB "
        "file): %r" % (row,))
    r = api.post("/api/seed/reset")
    assert r.status_code < 400
    j = api.recon_ok("2026-01")
    assert not any(e["kalla"] == "manuell" for e in j["enheter"]), (
        "FR-9: seed/reset also clears manual links")
    assert all(e["status"] == "ej matchad" and e["forvantad_belopp"] is None
               for e in j["enheter"]), (
        "after reset only the seeded demo posture remains (no 2026 bookings)")


def test_fr10_spa_pins_view_strings_in_scripts(api):
    """Covers FR-10 / FR-11 / PASS_TO_PASS tab row. Sealed SPA string rule, no
    file-path guessing: BFS everything reachable from GET / (index + scripts +
    their same-origin import edges); every verbatim Swedish string the spec
    names must appear there — plus the hash route STRING ITSELF: the vacuous
    `betalningsstatus in blob` pin is dead (MC 13495), the tab label
    "Bokslut och betalningsstatus" contains that substring and alone proves
    nothing about the route; the spec pins hash `#/betalningsstatus`, so the
    route-shaped token must appear (a bare quoted route key "betalningsstatus"
    is accepted because hash routers legitimately register the key, not the
    hash, and hrefs may be assembled). And all seven existing tab labels
    (spec-amendment enumeration) must remain present."""
    blob, modules = _reachable_js(api.base)
    assert modules >= 1, "no scripts reachable from GET / — SPA not served"
    missing = [s for s in PINNED_SPA_STRINGS if s not in blob]
    assert not missing, (
        "FR-10/FR-11 view strings absent from the reachable SPA module graph "
        "(%d modules discovered from the served page): %r" % (modules, missing))
    assert re.search(r'\#/betalningsstatus\b|["\']betalningsstatus["\']', blob), (
        "FR-10 pins hash route `#/betalningsstatus`: the route string itself "
        "(or its quoted route key) must appear in the reachable bundle — the "
        "tab label contains 'betalningsstatus' as a substring and alone does "
        "NOT prove the route is registered")
    tabs_missing = [t for t in EXISTING_TAB_LABELS if t not in blob]
    assert not tabs_missing, (
        "PASS_TO_PASS: the seven existing tab labels, enumerated verbatim in "
        "the spec amendments, must all remain present and reachable in the "
        "SPA (tab row): %r" % (tabs_missing,))


def test_fr1_p2p_existing_routes_respond(api):
    """Covers FR-1 (PASS_TO_PASS smoke rows exactly as the spec lists them):
    app boots (fixture); /api/units and /api/transactions respond as today;
    bulk-avgift books; the import endpoint answers with {imported, skipped}."""
    u = api.get("/api/units")
    assert u.status_code == 200, "GET /api/units -> %s" % u.status_code
    assert len(u.json()["items"]) == 36, "seed roster is 36 units"  # r_units.py: {"items":[...]}
    assert api.transactions(), "seeded /api/transactions must be non-empty"
    b = api.bulk_avgift("2026-02", 43)
    assert b.status_code < 300, (
        "PASS_TO_PASS: bulk-avgift books, got %s %s" % (b.status_code, b.text[:200]))
    imp = api.upload_ok("2026-02-10,10.00,inflow,avgift,kvitto,,S1")
    assert imp["imported"] == 1
