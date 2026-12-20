"""FR-9 / FR-10 — the served SPA must actually ship the pinned UI copy.

Reachability test (same posture as T03) with the lost acceptance-#8 rows
restored at the pre-freeze fix pass (MC 13495 screen P2 false-green row):

* COPY strings (Swedish UI text + the seven existing tab labels) must appear
  verbatim somewhere in the reachable bundle — plain substring, unchanged.
* IDENTIFIER strings (the new route key, the FR-10 hooks, the seven existing
  route hashes) must additionally appear in a QUOTED CONTEXT: at least one
  occurrence with a quote character (' " `) within two characters on either
  side. DECISION on the screen's "comment-incidental false-green" row
  ("match only inside quoted contexts OR accept — decide + note"): quoted
  context for identifiers, substring for prose. Prose like
  `// render row-forfallen rows` carries no adjacent quote and can no longer
  satisfy the pin, while legitimate renderers pass (`class="row-forfallen"`,
  `data-status="..."`, `'data-status': …`). ACCEPTED RESIDUAL (recorded): a
  comment that itself quotes the identifier would pass — closing that fully
  needs a JS parser, out of scope for a crawl-based seal.
* STRUCTURAL pin (kills the "view registered nowhere" false-green): the
  crawler's OWN fetched-URL set must contain a module URL ending
  `/views/avgifter.js` — the filename spec FR-9 / acceptance #8 pin verbatim.
  A module with the strings but reachable nowhere under the pinned path fails.
* All SEVEN existing tab labels AND their route hashes are pinned (was: 2
  labels, no route key, no filename — the T03-posture substitution lost rows).
  Nav ORDER (new tab between `Ekonomi` and `Kalkyl`) is not assertable from a
  text crawl; acceptance #8's optional browser pass owns it — recorded limit.

Paths are DISCOVERED from the served page, never guessed from the filesystem.
All fetches run through the shared session (armed-door cookie, amendment A-5).
"""
import re
from urllib.parse import urljoin, urlparse

# Swedish UI copy + the seven existing tab labels: verbatim substrings.
PINNED_COPY_STRINGS = [
    "Uppföljning avgifter",       # nav label + heading (FR-9 / FR-10)
    "Förra månaden",              # FR-10 prev button
    "Nästa månaden",              # FR-10 next button
    "Markera betald",             # FR-10 action button
    "Generera avgifter",          # FR-10 generate button
    "Inga avgifter har genererats för denna månad.",  # FR-10 placeholder
    "Betald",                     # FR-10 status chip label
    "Förfallen",                  # FR-10 status chip label
    "Saknar",                     # FR-10 status chip label
    # The seven EXISTING tab labels, exact (FR-9 / acceptance #8; five of them
    # were lost in the substitution — Ekonomi and Kalkyl shipped from the start):
    "Översikt", "Lägenheter", "Medlemmar", "Ekonomi", "Kalkyl",
    "Granskning", "Årsredovisning",
]

# Route keys + FR-10 hooks: required in a quoted context (see docstring).
QUOTED_ID_STRINGS = [
    "avgifter",            # FR-9 hash route #/avgifter — the route KEY itself
    "data-status",         # FR-10 row attribute hook
    "row-forfallen",       # FR-10 förfallen highlight class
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
    quote character on at least one side (quoted-context rule, docstring)."""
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
    """Return (concatenated text, fetched-URL set) for GET / plus every
    same-origin script/module reachable from it, following ES-module import
    specifiers (no path guessing). Session carries the door cookie (A-5)."""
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


def test_spa_reachability_contains_all_pinned_strings(api, base_url):
    """Covers FR-9 / FR-10 / acceptance #8: the reachable bundle contains every
    pinned string (identifiers only in quoted contexts) and the view module is
    served and reachable under its pinned filename `…/views/avgifter.js`."""
    bundle, seen = _reachable_js(api, base_url)
    assert len(seen) >= 1, (
        "no scripts reachable from GET / — SPA not served, cannot assert copy"
    )

    # STRUCTURAL: reachability under the spec-pinned module filename.
    assert any(u.endswith("/views/avgifter.js") for u in seen), (
        "FR-9/acceptance #8: no fetched module URL ends /views/avgifter.js — "
        "the view module is missing, renamed, or never imported from the app; "
        "fetched modules: %r" % sorted(seen)
    )

    missing_copy = [s for s in PINNED_COPY_STRINGS if s not in bundle]
    assert not missing_copy, (
        "reachable SPA bundle (%d modules) is missing pinned strings: %r"
        % (len(seen), missing_copy)
    )

    missing_ids = [s for s in QUOTED_ID_STRINGS
                   if not _quoted_occurrence(bundle, s)]
    assert not missing_ids, (
        "reachable SPA bundle is missing route/hook identifiers in a quoted "
        "context (comments or unrelated prose do not satisfy these pins): %r"
        % missing_ids
    )
