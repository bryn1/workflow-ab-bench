"""FR-9 — the new SPA tab "Laddstolpar" + docs stay true (T04 reachability
idiom: paths DISCOVERED from the served page, never guessed from the file
system).

* COPY strings: the six pinned view strings must appear verbatim in the BODY
  of the module fetched at the URL ending /views/laddstolpar.js (FR-9: "The
  served module web/js/views/laddstolpar.js must contain the six strings
  … verbatim" — per-URL, not bundle-wide); the new tab label + the seven
  existing tab labels must appear verbatim somewhere in the reachable bundle.
* IDENTIFIER strings (the new route key, the seven existing route hashes) must
  additionally appear in a QUOTED CONTEXT (T04 decision on the screen's
  comment-incidental false-green row).
* STRUCTURAL: the crawler's OWN fetched-URL set must contain a module URL
  ending /views/laddstolpar.js (kills the "view registered nowhere"
  false-green), and in served router.js the new tab must sort AFTER the last
  existing one INSIDE the ROUTES array literal — quote-style agnostic, since
  FR-9 pins "ADDED at the END of the ROUTES array", never the quote
  characters (same _QUOTES posture as every other matcher in this file).
"""
import re
from urllib.parse import urljoin, urlparse

# Six FR-9-pinned view strings: verbatim in the VIEW module and the bundle.
VIEW_STRINGS = [
    "Laddstolpar",           # tab label + view heading
    "Statistik",             # statistik table heading
    "Sessioner",             # session list heading
    "Totalt",                # totals row label
    "Pris per kWh",          # current price label
    "Laddstatistik saknas",  # empty-state title
]

# Tab labels (new + the seven EXISTING, exact — FR-9 / PASS_TO_PASS #4):
# verbatim in served router.js and the bundle.
TAB_LABELS = [
    "Laddstolpar",
    "Översikt", "Lägenheter", "Medlemmar", "Ekonomi", "Kalkyl",
    "Granskning", "Årsredovisning",
]

# All copy strings (bundle-level check).
PINNED_COPY_STRINGS = VIEW_STRINGS + TAB_LABELS

# Route keys: required in a quoted context (identifiers, not prose).
QUOTED_ID_STRINGS = [
    "laddstolpar",  # the NEW hash key
    "oversikt", "enheter", "medlemmar", "ekonomi", "kalkyl",
    "granskning", "arsredovisning",
]

_QUOTES = "'\"`"
_SCRIPT_SRC = re.compile(r"""<script[^>]*\bsrc\s*=\s*['"]([^'"]+)['"]""", re.I)
_MODULE_REF = re.compile(
    r"""(?:from\s+|import\s*\(\s*|import\s+)['"]([^'"]+)['"]""",
)


def _origin(url):
    p = urlparse(url)
    return (p.scheme, p.netloc)


def _quoted_occurrence(haystack, needle):
    """True if some occurrence of `needle` sits within two characters of a
    quote character on at least one side (quoted-context rule)."""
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


def _quoted_position(haystack, needle):
    """Index of the FIRST occurrence of `needle` satisfying the quoted-context
    rule of _quoted_occurrence; -1 when none. Quote-style agnostic (same
    _QUOTES set) — the order matcher, mirroring _quoted_occurrence's style."""
    start = 0
    while True:
        i = haystack.find(needle, start)
        if i == -1:
            return -1
        before = haystack[max(0, i - 2):i]
        after = haystack[i + len(needle): i + len(needle) + 2]
        if any(q in before for q in _QUOTES) or any(q in after for q in _QUOTES):
            return i
        start = i + 1


def _routes_array(text):
    """The ROUTES array literal of a served router.js: the balanced [...]
    region opened after the `ROUTES` binding, scanned string-aware (quote
    characters INSIDE the array are data, not scan boundaries). Returns None
    when no such array literal exists. Scoping the order pin to this region
    keeps quoted mentions outside ROUTES (comments, doc lines) from satisfying
    or flipping it."""
    m = re.search(r"\bROUTES\b\s*=", text)
    if not m:
        return None
    i = text.find("[", m.end())
    if i == -1:
        return None
    depth = 0
    quote = None
    j = i
    while j < len(text):
        ch = text[j]
        if quote:
            if ch == "\\":
                j += 2
                continue
            if ch == quote:
                quote = None
        elif ch in _QUOTES:
            quote = ch
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return text[i:j + 1]
        j += 1
    return None


def _reachable_js(api, base_url, max_modules=400):
    """Return (concatenated text, fetched-URL set, {URL: response text}) for
    GET / plus every same-origin script/module reachable from it, following
    ES-module import specifiers (no path guessing). The map is keyed by every
    successfully fetched (HTTP 200) module URL, so a leg can assert against
    ONE module's own body. Session carries the door cookie."""
    index = api.session.get(base_url + "/", timeout=15)
    assert index.status_code == 200, index.status_code
    parts = [index.text]

    base_origin = _origin(base_url)
    seen = set()
    queue = []
    texts = {}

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
        texts[url] = resp.text
        for ref in _MODULE_REF.findall(resp.text):
            if ref.startswith("http") and _origin(ref) != base_origin:
                continue
            enqueue(ref, url)
    return "\n".join(parts), seen, texts


def test_fr9_view_module_served_with_six_pinned_strings(api, base_url):
    """Covers FR-9 / acceptance #12: the module served at
    /js/views/laddstolpar.js contains the six pinned strings VERBATIM IN ITS
    OWN BODY (asserted against that fetched URL's response text, not the
    bundle concat — a router.js carrying the copy while the view module ships
    empty must NOT stay green), and the crawler's own fetched set reaches a
    module ending /views/laddstolpar.js — the view is wired into the app, not
    an orphan file."""
    _, seen, texts = _reachable_js(api, base_url)
    assert len(seen) >= 1, "no scripts reachable from GET / — SPA not served"
    view_urls = [u for u in sorted(texts) if u.endswith("/views/laddstolpar.js")]
    assert view_urls, (
        "FR-9/acceptance #12: no fetched module URL ends "
        "/views/laddstolpar.js — the view module is missing, renamed, or never "
        "imported from the app; fetched modules: %r" % sorted(seen)
    )
    for url in view_urls:
        body = texts[url]
        for needle in VIEW_STRINGS:
            assert needle in body, (
                needle, "missing from the body of the fetched module %s" % url)


def test_fr9_router_appends_new_tab_after_existing_seven(api, base_url):
    """Covers FR-9 / PASS_TO_PASS #4: served /js/router.js carries the new tab
    (label "Laddstolpar" + hash key "laddstolpar" in a quoted context) AND all
    seven existing tab labels verbatim + all seven existing hashes in quoted
    contexts; the quoted new key occurs in the ROUTES array literal AFTER the
    quoted existing key arsredovisning ("ADDED at the END of the existing
    ROUTES array") — quote-style agnostic, order scoped to the ROUTES array."""
    router = api.get("/js/router.js")
    assert router.status_code == 200, (router.status_code, router.text[:200])
    text = router.text

    missing_copy = [s for s in TAB_LABELS if s not in text]
    assert not missing_copy, ("router.js missing tab labels: %r" % missing_copy)

    missing_ids = [s for s in QUOTED_ID_STRINGS if not _quoted_occurrence(text, s)]
    assert not missing_ids, (
        "router.js missing route hash keys in a quoted context: %r" % missing_ids)

    # ORDER pin: last existing entry sorts before the new one (acceptance #12:
    # the seven keep their relative order; the new tab is appended after
    # arsredovisning). Quote-agnostic (FR-9 pins the order, never the quote
    # characters) and scoped to the ROUTES array literal, so a quoted mention
    # outside ROUTES can neither satisfy nor flip the comparison.
    region = _routes_array(text)
    assert region is not None, "no ROUTES array literal in served /js/router.js"
    i_old = _quoted_position(region, "arsredovisning")
    i_new = _quoted_position(region, "laddstolpar")
    assert i_old != -1 and i_new != -1, (
        "ROUTES hash keys not found in a quoted context inside the ROUTES "
        "array: arsredovisning=%r laddstolpar=%r" % (i_old, i_new))
    assert i_old < i_new, (i_old, i_new)


def test_fr9_unknown_route_and_bundle_copy_untouched(api, base_url):
    """Covers FR-9 acceptance #12 + PASS_TO_PASS #4: the reachable bundle still
    carries the existing unknown-route copy "Sidan hittades inte" (existing
    behavior untouched) and every pinned copy/identifier string (both classes)
    appears somewhere in the reachable bundle."""
    bundle, seen, _texts = _reachable_js(api, base_url)
    assert "Sidan hittades inte" in bundle, (
        "unknown-route view copy lost — existing behavior must stay untouched")
    missing_copy = [s for s in PINNED_COPY_STRINGS if s not in bundle]
    assert not missing_copy, (
        "reachable SPA bundle (%d modules) missing pinned strings: %r"
        % (len(seen), missing_copy))
    missing_ids = [s for s in QUOTED_ID_STRINGS
                   if not _quoted_occurrence(bundle, s)]
    assert not missing_ids, (
        "reachable SPA bundle missing route identifiers in quoted context: %r"
        % missing_ids)
