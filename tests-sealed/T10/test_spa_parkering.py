"""FR-12 — the served SPA must actually ship the pinned view.

T04 idiom (same posture as tests-sealed/T04/test_spa_reachability.py):
* COPY strings (Swedish UI text) — plain verbatim substrings of the reachable
  bundle / served module.
* IDENTIFIER strings (route hashes) — additionally in a QUOTED CONTEXT (a
  quote char within two chars on either side), so prose/comments cannot
  satisfy the pin.
* STRUCTURAL — the crawler's OWN fetched-URL set must contain a module URL
  ending /views/parkering.js: strings that are reachable nowhere under the
  pinned path fail.
* The seven existing tabs keep exact labels + hashes (PASS_TO_PASS #4), and
  the new tab is APPENDED LAST in router.js's ROUTES array (hash
  'parkering', label 'Parkeringsplatser och kö' — FR-12).
Paths are DISCOVERED from the served page, never guessed from the filesystem;
the served-docs rows go through the same door-cookie session.
"""
import re
from urllib.parse import urljoin, urlparse

from conftest import MODULE_REF, SCRIPT_SRC

PARKERING_COPY = [
    "Parkeringsplatser och kö",   # nav label + view heading
    "Parkeringsplatser", "Kö", "Statistik",                 # section headings
    "Ledig", "Erbjuden", "Kopplad", "I kö",                 # status chips
    "Erbjud plats", "Acceptera", "Tacka nej", "Lämna kön",  # action buttons
    "Ta bort plats",
    "Ny plats", "Skriv upp i kö",                            # form submits
    "Inga parkeringsplatser", "Kön är tom",                  # empty-state titles
]

EXISTING_TABS = [("oversikt", "Översikt"), ("enheter", "Lägenheter"),
                 ("medlemmar", "Medlemmar"), ("ekonomi", "Ekonomi"),
                 ("kalkyl", "Kalkyl"), ("granskning", "Granskning"),
                 ("arsredovisning", "Årsredovisning")]

_QUOTES = "'\"`"


def _origin(url):
    p = urlparse(url)
    return (p.scheme, p.netloc)


def _quoted_occurrence(haystack, needle):
    start = 0
    while True:
        i = haystack.find(needle, start)
        if i == -1:
            return False
        before = haystack[max(0, i - 2):i]
        after = haystack[i + len(needle): i + len(needle) + 2]
        if any(q in before for q in _QUOTES) or any(q in after for q in _QUOTES):
            return True
        start = i + 1


def _reachable_js(api, base_url, max_modules=400):
    index = api.session.get(base_url + "/", timeout=15)
    assert index.status_code == 200, index.status_code
    parts = [index.text]
    base_origin = _origin(base_url)
    seen = set()
    queue = []

    def enqueue(href, importer):
        candidate = urljoin(importer, href)
        if _origin(candidate) != base_origin:
            return
        clean = candidate.split("?")[0].split("#")[0]
        if clean in seen or clean.endswith(".css"):
            return
        seen.add(clean)
        queue.append(clean)

    for src in SCRIPT_SRC.findall(index.text):
        enqueue(src, base_url + "/")

    fetched = 0
    while queue and fetched < max_modules:
        url = queue.pop(0)
        resp = api.session.get(url, timeout=15)
        fetched += 1
        if resp.status_code != 200:
            continue
        parts.append(resp.text)
        for ref in MODULE_REF.findall(resp.text):
            if ref.startswith("http") and _origin(ref) != base_origin:
                continue
            enqueue(ref, url)
    return "\n".join(parts), seen


def test_spa_bundle_ships_reachable_parkering_view(api, base_url):
    """Covers FR-12/acceptance #15 structural leg: the view module is served
    and REACHABLE under its pinned filename, the new route hash appears in a
    quoted context, and every FR-12 Swedish copy string occurs verbatim in
    the reachable bundle."""
    bundle, seen = _reachable_js(api, base_url)
    assert len(seen) >= 1, "no scripts reachable from GET / — SPA not served"

    assert any(u.endswith("/views/parkering.js") for u in seen), (
        "FR-12: no fetched module URL ends /views/parkering.js — the view is "
        "missing, renamed, or never imported from the app; fetched: %r"
        % sorted(seen))
    assert _quoted_occurrence(bundle, "parkering"), (
        "route hash 'parkering' must appear as a quoted identifier, not prose")

    missing = [s for s in PARKERING_COPY if s not in bundle]
    assert not missing, (
        "reachable SPA bundle (%d modules) is missing pinned strings: %r"
        % (len(seen), missing))


def test_router_js_tab_leg(api):
    """Covers FR-12 + PASS_TO_PASS #4 served-docs rows: GET /js/router.js —
    the new tab {hash 'parkering', label 'Parkeringsplatser och kö'} is the
    LAST ROUTES entry (appended, per FR-12), and the seven existing tabs keep
    their exact hashes, labels and relative order."""
    r = api.get("/js/router.js")
    assert r.status_code == 200, (r.status_code, r.text[:200])
    src = r.text

    # The ROUTES array (the nav's source of truth) is the ONLY thing whose
    # order is contractually pinned (FR-12 + PASS_TO_PASS #4); occurrences of
    # a hash in comments/imports elsewhere in the file are not orderable.
    m = re.search(r"ROUTES\s*=\s*\[(.*?)\];", src, re.S)
    assert m, "no `ROUTES = [ ... ];` array found in the served router.js"
    routes_src = m.group(1)

    assert "Parkeringsplatser och kö" in routes_src, \
        "new tab label missing from the ROUTES array"
    assert _quoted_occurrence(routes_src, "parkering"), \
        "route hash 'parkering' not a quoted id inside ROUTES"

    positions = []
    for h, label in EXISTING_TABS:
        assert label in routes_src, "existing tab label %r lost" % label
        assert _quoted_occurrence(routes_src, h), "existing route hash %r lost" % h
        positions.append(routes_src.index(h))
    assert positions == sorted(positions), (
        "the seven existing hashes lost their order in ROUTES: %r" % positions)
    assert positions[-1] < routes_src.rindex("parkering"), (
        "FR-12 pins the new tab APPENDED as the LAST ROUTES entry")


def test_parkering_view_module_strings_leg(api):
    """Covers FR-12/acceptance #15 content rows on the served view module:
    every pinned FR-12 string verbatim in /js/views/parkering.js, and the
    money display reuses fmtKr2 (spec §Context SPA idioms: reuse, do not
    fork — the view must IMPORT the shared helper)."""
    r = api.get("/js/views/parkering.js")
    assert r.status_code == 200, (r.status_code, r.text[:200])
    src = r.text

    missing = [s for s in PARKERING_COPY if s != "Kö" and s not in src]
    assert not missing, "view module missing FR-12 strings: %r" % missing
    assert re.search(r"\bKö\b", src), "section heading 'Kö' (whole word) missing"
    assert "fmtKr2" in src, "FR-12: money must display via the shared fmtKr2"
