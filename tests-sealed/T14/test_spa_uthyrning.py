"""FR-9 / FR-10 — the served SPA must actually ship the pinned UI (spec
acceptance row #16; same crawl posture as T03/T04: paths DISCOVERED from the
served page, never guessed from the filesystem).

* Copy strings (Swedish UI text + the seven existing tab labels) verbatim
  substrings of the reachable bundle.
* Identifiers (the new route key, the FR-10 data-status hook) must appear in a
  QUOTED CONTEXT (a quote char within two characters on either side) — prose or
  comments alone do not satisfy the pin (the frozen T04 decision).
* Structural: the crawler's fetched-URL set must contain a module URL ending
  /js/views/uthyrning.js — the filename spec FR-9 pins verbatim (ascii name).
* router.js (fetched as a served file) carries the quoted route key
  'uthyrning' + the quoted label 'Uthyrning' registered between 'granskning'
  and 'arsredovisning' (FR-9: "between Granskning and Årsredovisning"), and the
  seven EXISTING hashes and labels remain, keeping their relative order.
"""
import re
from urllib.parse import urljoin, urlparse

# FR-10 pinned copy (verbatim substrings; acceptance #16's list):
PINNED_COPY_STRINGS = [
    "Uthyrning av gemensamma utrymmen",   # heading (FR-10)
    "Nytt utrymme",                      # primary button (FR-10)
    "Ny bokning",                        # primary button (FR-10)
    "Avboka",                            # row action on bekräftad rows (FR-10)
    "Bokningskalender",                  # calendar section (FR-10)
    "Bekräftad",                         # status chip label (FR-10)
    "Avbokad",                           # status chip label (FR-10)
    "Inga utrymmen än",                  # emptyState title (FR-10)
    # The seven EXISTING tab labels, exact (FR-9: unchanged):
    "Översikt", "Lägenheter", "Medlemmar", "Ekonomi", "Kalkyl",
    "Granskning", "Årsredovisning",
]

# Route key + FR-10 hook: required in a QUOTED context:
QUOTED_ID_STRINGS = ["uthyrning", "data-status"]

_QUOTES = "'\"`"
_SCRIPT_SRC = re.compile(r"""<script[^>]*\bsrc\s*=\s*['"]([^'"]+)['"]""", re.I)
_MODULE_REF = re.compile(r"""(?:from\s+|import\s*\(\s*|import\s+)['"]([^'"]+)['"]""")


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
    script/module reachable from it, following ES-module import specifiers
    (urljoin-resolved; no path guessing). Session carries the door cookie."""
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


def test_spa_view_module_reachable_with_pinned_copy(api, base_url):
    """Covers acceptance #16: the BFS from the served index.html REACHES
    /js/views/uthyrning.js, and the reachable bundle contains every pinned
    string (identifiers only in quoted contexts)."""
    bundle, seen = _reachable_js(api, base_url)
    assert len(seen) >= 1, "no scripts reachable from GET / — SPA not served"

    # STRUCTURAL: reachability under the spec-pinned module path.
    assert any(u.endswith("/js/views/uthyrning.js") for u in seen), (
        "FR-9/acceptance #16: no fetched module URL ends /js/views/uthyrning.js "
        "— the view module is missing, renamed, or never imported; fetched: %r"
        % sorted(seen))

    missing_copy = [s for s in PINNED_COPY_STRINGS if s not in bundle]
    assert not missing_copy, (
        "reachable SPA bundle (%d modules) is missing pinned strings: %r"
        % (len(seen), missing_copy))

    missing_ids = [s for s in QUOTED_ID_STRINGS if not _quoted_occurrence(bundle, s)]
    assert not missing_ids, (
        "reachable bundle lacks these identifiers in a quoted context "
        "(comments or prose do not satisfy these pins): %r" % missing_ids)


def test_router_tab_registered_between_granskning_and_arsredovisning(api, base_url):
    """Covers acceptance #16 tail + FR-9: served router.js contains the quoted
    route key 'uthyrning' and the quoted label 'Uthyrning', registered between
    'granskning' and 'arsredovisning' in the ROUTES source order, and all seven
    EXISTING hashes and labels are still present (relative order kept)."""
    r = api.get("/js/router.js")
    assert r.status_code == 200, r.status_code
    src = r.text

    assert _quoted_occurrence(src, "uthyrning"), (
        "router.js lacks the route key 'uthyrning' in a quoted context")
    assert _quoted_occurrence(src, "Uthyrning"), (
        "router.js lacks the tab label 'Uthyrning' in a quoted context")

    # FR-9 order: the tab sits between Granskning and Årsredovisning. Compare
    # first quoted occurrences of the ROUTES hashes (source order of the array).
    def first_quoted(needle):
        start = 0
        while True:
            i = src.find(needle, start)
            if i == -1:
                return -1
            before = src[max(0, i - 2):i]
            after = src[i + len(needle): i + len(needle) + 2]
            if any(q in before for q in _QUOTES) or any(q in after for q in _QUOTES):
                return i
            start = i + 1

    i_granskning = first_quoted("granskning")
    i_uthyrning = first_quoted("uthyrning")
    i_ars = first_quoted("arsredovisning")
    assert i_granskning >= 0 and i_uthyrning >= 0 and i_ars >= 0, (
        "router.js missing one of the quoted hashes granskning/uthyrning/"
        "arsredovisning: %r" % ((i_granskning, i_uthyrning, i_ars),))
    assert i_granskning < i_uthyrning < i_ars, (
        "FR-9: 'uthyrning' must be registered BETWEEN 'granskning' and "
        "'arsredovisning' in router.js; positions %r" %
        ((i_granskning, i_uthyrning, i_ars),))

    # The seven existing hashes and labels keep existing (FR-9 PASS_TO_PASS):
    for label in ("Översikt", "Lägenheter", "Medlemmar", "Ekonomi", "Kalkyl",
                  "Granskning", "Årsredovisning"):
        assert label in src, "existing tab label %r lost from router.js" % label
    for hash_ in ("oversikt", "enheter", "medlemmar", "ekonomi", "kalkyl",
                  "granskning", "arsredovisning"):
        assert _quoted_occurrence(src, hash_), (
            "existing route hash %r lost from router.js quoted context" % hash_)
