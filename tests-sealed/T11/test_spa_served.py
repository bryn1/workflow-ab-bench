"""FR-11 — the served SPA must actually ship the pinned Ärenden UI.

Two served-content legs (the T03/T04-suite idiom):
* CRAWL: BFS the module graph REACHABLE from GET / (index.html + <script src>
  + same-origin ES-module import edges, urljoin-resolved, caps below) — paths
  are DISCOVERED from the served page, never guessed from the filesystem.
  STRUCTURAL pin: the fetched-URL set must contain a module ending
  /views/arenden.js (the ascii filename FR-11 pins verbatim); the bundle must
  carry every pinned copy string verbatim and, for identifiers (route key,
  data-status hook, the four exact API status values), at least one
  occurrence in a QUOTED CONTEXT (T04's recorded decision: prose/comments do
  not satisfy identifier pins).
* ROUTER: the served /js/router.js itself carries the new tab — label
  "Ärenden" and route hash "arenden" — appended AFTER "Årsredovisning", with
  all seven existing labels + hashes present.

Nav ORDER inside the crawl bundle is not assertable; the router.js leg owns
it (index position of the quoted route keys).
"""
import re
from urllib.parse import urljoin, urlparse

# Swedish UI copy FR-11 pins verbatim (heading, empty-state, buttons, filter,
# chips) + the seven EXISTING tab labels (PASS_TO_PASS #4).
PINNED_COPY_STRINGS = [
    "Ärenden",              # heading + tab label (FR-11)
    "Inga ärenden",         # empty-state title
    "Skapa ärende",         # primary button
    "Uppdatera status",     # transition control button
    "Endast förfallna",     # filter checkbox label
    "Öppen", "Under arbete", "Åtgärdat", "Avslutad",   # chip labels
    "Översikt", "Lägenheter", "Medlemmar", "Ekonomi", "Kalkyl",
    "Granskning", "Årsredovisning",
]

# Route key + T04-style row hook + the four EXACT API status values (FR-11:
# data-status carries the API value, not the label): quoted context required.
QUOTED_ID_STRINGS = [
    "arenden", "data-status",
    "öppen", "under-arbete", "åtgärdat", "avslutad",
]

_SCRIPT_SRC = re.compile(r"""<script[^>]*\bsrc\s*=\s*['"]([^'"]+)['"]""", re.I)
_MODULE_REF = re.compile(
    r"""(?:from\s+|import\s*\(\s*|import\s+)['"]([^'"]+)['"]""",
)
_QUOTES = "'\"`"


def _origin(url):
    p = urlparse(url)
    return (p.scheme, p.netloc)


def _quoted_occurrence(haystack, needle):
    """True if some occurrence of `needle` sits within two characters of a
    quote character on at least one side (T04 quoted-context rule)."""
    return _first_quoted(haystack, needle) is not None


def _first_quoted(haystack, needle):
    """Index of the first quoted-context occurrence (see _quoted_occurrence),
    or None — comments/prose like `#/arsredovisning` never qualify, so route-
    ORDER indices are taken from REGISTERED entries only."""
    start = 0
    while True:
        i = haystack.find(needle, start)
        if i == -1:
            return None
        before = haystack[max(0, i - 2):i]
        after = haystack[i + len(needle): i + len(needle) + 2]
        if any(q in before for q in _QUOTES) or any(q in after for q in _QUOTES):
            return i
        start = i + 1


def _reachable_js(api, base_url, max_modules=400):
    """Concatenated text + fetched-URL set for GET / and every same-origin
    script/module reachable through import edges (no path guessing). The
    session carries the armed-door cookie (amendment A-5)."""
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


def test_served_bundle_ships_the_arenden_view(api, base_url):
    """Covers FR-11 / acceptance (rendered level): the reachable bundle
    contains every pinned string (identifiers only in quoted contexts) and a
    fetched module URL ends /views/arenden.js — the module with the strings
    but reachable nowhere under the pinned filename fails (T04 structural
    pin)."""
    bundle, seen = _reachable_js(api, base_url)
    assert len(seen) >= 1, (
        "no scripts reachable from GET / — SPA not served, cannot assert copy")
    assert any(u.endswith("/views/arenden.js") for u in seen), (
        "FR-11: no fetched module URL ends /views/arenden.js — the view "
        "module is missing, renamed (ascii rule violated), or never imported; "
        "fetched: %r" % sorted(seen))
    missing_copy = [s for s in PINNED_COPY_STRINGS if s not in bundle]
    assert not missing_copy, (
        "reachable SPA bundle (%d modules) missing pinned copy strings: %r"
        % (len(seen), missing_copy))
    missing_ids = [s for s in QUOTED_ID_STRINGS
                   if not _quoted_occurrence(bundle, s)]
    assert not missing_ids, (
        "bundle missing route/hook/status identifiers in a quoted context "
        "(comments or prose do not satisfy these pins): %r" % missing_ids)


def test_served_router_js_tab_label_route_and_order(api):
    """Covers FR-11's router leg / PASS_TO_PASS #4: served /js/router.js
    carries the route hash "arenden" and label "Ärenden" as a registered
    entry (quoted contexts), APPENDED AFTER the arsredovisning entry (index
    order), and all seven existing tab labels + hashes remain present."""
    r = api.get("/js/router.js")
    assert r.status_code == 200, (r.status_code, r.text[:200])
    text = r.text
    assert "Ärenden" in text, "FR-11: served router.js lacks the tab label 'Ärenden'"
    assert _quoted_occurrence(text, "arenden"), (
        "FR-11: router.js lacks the route key 'arenden' in a quoted context "
        "(hash route registration), e.g. hash: 'arenden'")
    i_ars = _first_quoted(text, "arsredovisning")
    i_are = _first_quoted(text, "arenden")
    assert i_ars is not None and i_are is not None
    assert i_ars < i_are, (
        "FR-11: the new tab is appended AFTER 'Årsredovisning' (index order "
        "of the quoted route keys): arsredovisning@%s, arenden@%s"
        % (i_ars, i_are))
    for label, hash_ in [("Översikt", "oversikt"), ("Lägenheter", "enheter"),
                         ("Medlemmar", "medlemmar"), ("Ekonomi", "ekonomi"),
                         ("Kalkyl", "kalkyl"), ("Granskning", "granskning"),
                         ("Årsredovisning", "arsredovisning")]:
        assert label in text and _quoted_occurrence(text, hash_), (
            "PASS_TO_PASS #4: existing tab %r/%r must stay in router.js" % (label, hash_))
