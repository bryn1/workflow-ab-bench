"""FR-9/FR-10 — the served SPA must actually ship the Försäkring tab and the
pinned UI copy (acceptance #14).

Same crawl posture as the T04 sealed suite: paths are DISCOVERED from the
served page (script srcs + ES-module import specifiers, urljoin-resolved — no
path guessing, no filesystem peeking); every fetch runs through the shared
armed-door session.

* COPY strings (Swedish prose): verbatim substrings of the reachable bundle.
* IDENTIFIER strings: additionally required in a QUOTED CONTEXT (a quote
  within two chars on either side) — comments cannot satisfy the pin.
* STRUCTURAL: the crawler's own fetched-URL set must contain a module ending
  `/views/forsakring.js` (the ascii filename FR-9 pins) — the view being
  reachable-from-nothing is exactly the false-green this leg kills.
* VIEW-BODY leg (F13 FIX-2, the T11 SPA leg's precedent for its four statuses):
  the FR-10 status-chip labels, the `data-status` API values and the three
  section/strip headings are additionally pinned in the SERVED VIEW MODULE's
  OWN body — the bundle concat alone could be satisfied by a copy string
  living in any other reachable module, and `Policys` / `Anmälda skador` /
  `Årsstatistik` are exactly the headings FR-10 pins verbatim.
* router.js leg: the served ROUTES array's (hash, label) pairs, in order, are
  the pinned eight — the seven existing tabs keep labels/hashes/relative
  order and `Försäkring`/`forsakring` sits between Kalkyl and Granskning.
"""
import re
from urllib.parse import urljoin, urlparse

# Swedish UI copy (FR-10, verbatim): heading, primary buttons, row actions,
# empty-state title, status-chip labels — plus the seven EXISTING tab labels
# (FR-9).
PINNED_COPY_STRINGS = [
    "Försäkring och skador",      # view heading (FR-10)
    "Ny policy",                  # FR-10 primary button → drawer posting FR-2
    "Ny skada",                   # FR-10 primary button → drawer posting FR-4
    "Bedöm",                      # FR-10 row action on inrapporterad rows
    "Avsluta",                    # FR-10 row action on bedömd rows
    "Inga försäkringar än",       # emptyState title (FR-10)
    "Lägg till en policy eller anmäl en skada.",  # emptyState description
    "Antal skador",               # Årsstatistik strip labels (FR-10)
    "Summa utbetalning",
    "Premie",
    "Inrapporterad", "Bedömd", "Avslutad",   # FR-10 status-chip labels
    # the seven EXISTING tab labels, exact (FR-9) + the new label:
    "Översikt", "Lägenheter", "Medlemmar", "Ekonomi", "Kalkyl",
    "Granskning", "Årsredovisning", "Försäkring",
]

# Route key + FR-10 hooks: required in a QUOTED context (T04 idiom). The three
# machine words are the EXACT API values the `data-status` attribute must carry
# (FR-10 — the T11 suite's status-value pins are the intra-benchmark precedent).
QUOTED_ID_STRINGS = [
    "forsakring",     # FR-9 hash route #/forsakring — the route KEY itself
    "data-status",    # FR-10 status-chip attribute, value = exact API word
    "inrapporterad", "bedömd", "avslutad",   # data-status API values (FR-6/FR-10)
]

# F13 FIX-2: pinned in the served view module's OWN body (not the concat):
# chip labels + strip/section headings verbatim, API status words in a quoted
# context (the data-status values the chip carries).
VIEW_BODY_COPY = [
    "Inrapporterad", "Bedömd", "Avslutad",   # chip labels (FR-10)
    "Policys",                               # section heading (FR-10)
    "Anmälda skador",                        # section heading (FR-10)
    "Årsstatistik",                          # strip title (FR-10)
]
VIEW_BODY_IDS = ["inrapporterad", "bedömd", "avslutad"]

_QUOTES = "'\"`"
_SCRIPT_SRC = re.compile(r"""<script[^>]*\bsrc\s*=\s*['"]([^'"]+)['"]""", re.I)
_MODULE_REF = re.compile(r"""(?:from\s+|import\s*\(\s*|import\s+)['"]([^'"]+)['"]""")
# served router.js: the ROUTES array entries, in declaration order
_ROUTE_ENTRY = re.compile(
    r"""\{\s*hash:\s*['"]([^'"]+)['"]\s*,\s*label:\s*['"]([^'"]+)['"]""")

EXPECTED_ROUTES = [
    ("oversikt", "Översikt"),
    ("enheter", "Lägenheter"),
    ("medlemmar", "Medlemmar"),
    ("ekonomi", "Ekonomi"),
    ("kalkyl", "Kalkyl"),
    ("forsakring", "Försäkring"),   # FR-9: between Kalkyl and Granskning
    ("granskning", "Granskning"),
    ("arsredovisning", "Årsredovisning"),
]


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
    """(concatenated text, fetched-URL set) for GET / plus every same-origin
    module reachable through the import graph."""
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

    for src in _SCRIPT_SRC.findall(index.text):
        enqueue(src, base_url + "/")

    fetched = 0
    while queue and fetched < max_modules:
        url = queue.pop(0)
        resp = api.session.get(url, timeout=15)
        fetched += 1
        if resp.status_code != 200:
            continue
        parts.append(resp.text)
        for ref in _MODULE_REF.findall(resp.text):
            if ref.startswith("http") and _origin(ref) != base_origin:
                continue
            enqueue(ref, url)
    return "\n".join(parts), seen


def test_spa_reachability_ships_forsakring_view(api, base_url):
    """Acceptance #14 (bundle half): the module graph from GET / reaches
    /js/views/forsakring.js and the reachable bundle contains every pinned
    string; identifiers only in quoted contexts."""
    bundle, seen = _reachable_js(api, base_url)
    assert len(seen) >= 1, "no scripts reachable from GET / — SPA not served"

    assert any(u.endswith("/views/forsakring.js") for u in seen), (
        "FR-9/acceptance #14: no fetched module URL ends /views/forsakring.js — "
        "the view module is missing, renamed, or never imported; fetched: %r"
        % sorted(seen))

    missing_copy = [s for s in PINNED_COPY_STRINGS if s not in bundle]
    assert not missing_copy, (
        "reachable SPA bundle (%d modules) is missing pinned strings: %r"
        % (len(seen), missing_copy))

    missing_ids = [s for s in QUOTED_ID_STRINGS if not _quoted_occurrence(bundle, s)]
    assert not missing_ids, (
        "reachable SPA bundle is missing route/hook identifiers in a quoted "
        "context (comments or unrelated prose do not satisfy these pins): %r"
        % missing_ids)

    # F13 FIX-2 (view-BODY leg): the view module's OWN served body must carry
    # the FR-10 chip labels, the data-status API values (quoted) and the three
    # section/strip headings — a copy string parked in some other reachable
    # module keeps the concat green but fails here.
    view_url = next(u for u in sorted(seen) if u.endswith("/views/forsakring.js"))
    r_view = api.session.get(view_url, timeout=15)
    assert r_view.status_code == 200, (view_url, r_view.status_code)
    missing_view_copy = [s for s in VIEW_BODY_COPY if s not in r_view.text]
    assert not missing_view_copy, (
        "FR-10: served view module %s is missing pinned copy/headings in its "
        "own body: %r" % (view_url, missing_view_copy))
    missing_view_ids = [s for s in VIEW_BODY_IDS
                        if not _quoted_occurrence(r_view.text, s)]
    assert not missing_view_ids, (
        "FR-10/FR-6: served view module %s lacks the data-status API values "
        "in a quoted context: %r" % (view_url, missing_view_ids))


def test_served_router_tab_order_and_existing_tabs_intact(api):
    """FR-9 / acceptance #14 (router leg): GET /js/router.js — the ROUTES
    array's (hash, label) pairs IN ORDER are exactly the pinned eight; the
    seven existing tabs keep their labels, hashes and relative order, and
    Försäkring/forsakring sits between Kalkyl and Granskning."""
    r = api.get("/js/router.js")
    assert r.status_code == 200, (r.status_code, r.text[:200])
    routes = _ROUTE_ENTRY.findall(r.text)
    assert routes == EXPECTED_ROUTES, (
        "FR-9: served router.js ROUTES (hash,label) in order must be exactly "
        "the eight pinned tabs with Försäkring between Kalkyl and Granskning; "
        "got: %r" % (routes,))
