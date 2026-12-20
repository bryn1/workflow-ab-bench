"""Cross-cutting legs: FR-10 reset + restart, Q3 name snapshot vs member CRUD
(PASS_TO_PASS spot), FR-12 docs table, FR-11 served SPA tab.

Members are resolved BY VALUE (roster pinned against spec §C-6 in conftest);
the docs leg reads docs/ARCHITECTURE.md from the app repo (WFAB_APP_DIR) and
pins the NEW endpoints on TABLE ROWS (T03 idiom — prose pasting must not
pass); the SPA leg reuses the T04 reachability-crawl posture: copy strings as
substrings, route/label identifiers in QUOTED contexts, and the pinned module
filename reachable in the crawl's own fetched-URL set."""
import os
import re
from urllib.parse import urljoin, urlparse

import requests

from conftest import APP_DIR, SEED_MEMBER_NAMES, detail

_MSG_MEMBER_409 = "medlemmen refereras av rättighet"


# --- FR-10 / Q12 --------------------------------------------------------------

def test_g01_reset_wipes_new_tables_keeps_demo_seed(motes, api, seed_units):
    """Covers FR-10 / Q12 / acceptance #9 (reset half). After real data
    exists (planned + held meetings, punkter incl. a decided one, an extra
    member) POST /api/seed/reset answers 200 {"ok": true} and: meetings are
    GONE (empty list, old ids 404), punkter are gone (punkt-list 404s,
    överblivna empty for every date), while the UNCHANGED demo dataset is
    re-seeded: the 36 units and the ten §C-6 members (the extra member was
    a test row and must not survive either)."""
    extra = api.post("/api/members", json={"fornamn": "Extra",
                                           "efternamn": "Testsson",
                                           "inflyttad_date": "2026-01-01"})
    assert extra.status_code == 201, extra.text
    mote = motes.create_mote("2026-02-10", "Före reset").json()
    punkt = motes.create_punkt(mote["id"], "Punkt före reset").json()

    reset = api.post("/api/seed/reset")
    assert reset.status_code == 200, reset.text
    assert reset.json() == {"ok": True}, reset.text

    assert motes.list_motes().json() == {"items": []}
    assert motes.get_mote(mote["id"]).status_code == 404
    assert motes.list_punkter(mote["id"]).status_code == 404
    ov = motes.overblivna(as_of="2026-12-31")
    assert ov.json() == {"as_of": "2026-12-31", "punkter": []}, ov.json()

    assert len(seed_units) == 36  # units UNCHANGED (idempotence of the pin)
    full = [f"{m['fornamn']} {m['efternamn']}"
            for m in api.get_json("/api/members")["items"]]
    assert sorted(full) == sorted(SEED_MEMBER_NAMES), (
        "reset must wipe test members too and restore the §C-6 roster; got %r"
        % (full,))


def test_g02_rows_survive_server_restart(motes, wfab_db, spawn_server):
    """Covers FR-10 / Q12 / acceptance #9 (persistence half): a SECOND server
    process booted against the SAME BOSTADSRATT_DB file reads the meetings,
    punkter AND beslut exactly as the first server left them — rows live in
    SQLite, not process memory."""
    mote = motes.create_mote("2026-02-10", "Overlevande").json()
    punkt = motes.create_punkt(mote["id"], "Punkt som överlever").json()
    assert motes.put_mote(mote["id"], "2026-02-10", "Overlevande",
                          "avholden").status_code == 200
    assert motes.beslut(mote["id"], punkt["id"],
                        "förkastad").status_code == 200

    second = spawn_server(wfab_db)
    lst = second.get("/api/motes")
    assert lst.status_code == 200, lst.text
    assert lst.json()["items"] == [
        {"id": mote["id"], "datum": "2026-02-10", "amne": "Overlevande",
         "status": "avholden"}], lst.text

    punkter = second.get(f"/api/motes/{mote['id']}/punkter").json()["items"]
    assert [p["id"] for p in punkter] == [punkt["id"]], punkter
    assert punkter[0]["beslut"] == "förkastad", punkter[0]

    ov = second.get("/api/motes/overblivna", params={"as_of": "2026-06-01"})
    assert ov.json() == {"as_of": "2026-06-01", "punkter": []}, ov.text


# --- Q3 / E5 — name snapshot vs the UNCHANGED member CRUD -------------------

def test_g03_member_churn_does_not_corrupt_minutes(api, motes, members):
    """Covers E5 / Q3 (PASS_TO_PASS spot). (a) A member referenced by a
    RIGHTS row keeps its EXISTING delete contract byte-exactly: 409
    "medlemmen refereras av rättighet" — T09 must NOT widen it with a punkter
    check. (b) A punkt citing a NON-rights member deletes that member with
    204 (no new reference guard) while the punkt keeps reading with the frozen
    name snapshot. (c) RENAMING a member via the existing PUT never rewrites
    an existing punkt's ansvarig (minutes are historical documents)."""
    # (a) rights-referenced member: byte-exact existing 409
    rights = api.get_json("/api/rights")["items"]
    assert rights, "seed must reference members through rights (C-5 premise)"
    referenced = next(m for m in members if m["id"] == rights[0]["member_id"])
    blocked = api.delete(f"/api/members/{referenced['id']}")
    assert blocked.status_code == 409, blocked.text
    assert detail(blocked) == _MSG_MEMBER_409, blocked.text

    # (c) seed member + punkt citing them, then RENAME via existing PUT
    erik = next(m for m in members
                if f"{m['fornamn']} {m['efternamn']}" == "Erik Nilsson")
    mote = motes.create_mote("2026-02-10", "Snapshot-möte").json()
    punkt = motes.create_punkt(mote["id"], "Bevarat namn",
                               ansvarig="erik nilsson").json()
    assert punkt["ansvarig"] == "Erik Nilsson", punkt
    renamed = api.put(f"/api/members/{erik['id']}",
                      json={"fornamn": "Erika", "efternamn": "Nilsson",
                            "telefon": erik.get("telefon"),
                            "epost": erik.get("epost"),
                            "inflyttad_date": erik["inflyttad_date"]})
    assert renamed.status_code == 200, renamed.text
    listed = motes.list_punkter(mote["id"]).json()["items"][0]
    assert listed["ansvarig"] == "Erik Nilsson", (
        "Q3: the punkt must keep the FROZEN name after a rename; got %r"
        % listed)

    # (b) non-rights member: delete 204 despite the punkt citing them
    temp = api.post("/api/members", json={"fornamn": "Tina",
                                          "efternamn": "Temporsson",
                                          "inflyttad_date": "2026-01-01"})
    assert temp.status_code == 201, temp.text
    citing = motes.create_punkt(mote["id"], "Citerar Tina",
                                ansvarig="Tina Temporsson").json()
    assert citing["ansvarig"] == "Tina Temporsson"
    gone = api.delete(f"/api/members/{temp.json()['id']}")
    assert gone.status_code == 204, gone.text  # contract NOT widened
    rows = {p["id"]: p for p in motes.list_punkter(mote["id"]).json()["items"]}
    assert rows[citing["id"]]["ansvarig"] == "Tina Temporsson", (
        "E5: deleted member's punkter keep reading with the old name")


# --- FR-12 — docs stay true (T03 table-row idiom) ----------------------------

_DOC_ENDPOINTS = [
    "/motes",                                # POST + GET list
    "/motes/overblivna",                     # GET collection (FR-9)
    "/motes/{mote_id}",                      # GET / PUT / DELETE
    "/motes/{mote_id}/punkter",              # GET + POST
    "/motes/{mote_id}/punkter/{punkt_id}",   # PUT + DELETE
    "/motes/{mote_id}/punkter/{punkt_id}/beslut",  # POST FR-8
]


def test_g04_docs_architecture_gains_new_rows():
    """Covers FR-12. docs/ARCHITECTURE.md is EXTENDED with the new router
    module row and every new endpoint ON A TABLE ROW (line starting '|'; the
    doc idiom quotes paths WITHOUT the /api prefix — both spellings accepted,
    prose pasting must not pass). "No EXISTING pinned row changes" is
    diff-level and stays a recorded freeze-level gap (T03 posture)."""
    path = os.path.join(APP_DIR, "docs", "ARCHITECTURE.md")
    assert os.path.isfile(path), "expected docs/ARCHITECTURE.md in the app repo"
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    table = "\n".join(ln.strip() for ln in text.splitlines()
                      if ln.strip().startswith("|"))
    assert table, "docs/ARCHITECTURE.md has no Markdown tables at all"

    for ep in _DOC_ENDPOINTS:
        assert (f"/api{ep}" in table) or (f"`{ep}" in table), (
            "FR-12: %s must appear on a table row of the pinned API "
            "table, not only in prose" % ep)
    assert "r_motes.py" in table or "motes.py" in table, (
        "FR-12: the module table must gain the new router-module row")


# --- FR-11 — served SPA (T04 reachability posture, acceptance #10) ----------

_PINNED_COPY = [
    "Möten och protokoll",       # nav label + heading (FR-11)
    "Boka möte",                 # create-meeting button
    "Ny punkt",                  # punkt create button
    "Godkänn",                   # decision buttons
    "Förkasta",
    "Överblivna punkter",        # FR-9 section title
    "Inga möten har bokats",     # empty-state title
    "Planerad", "Avholden",      # status chip labels
    "Markera som avhållet",      # planerad-row action (Q11 copy)
]

# The seven EXISTING tab labels must all still be present in the BUNDLE
# (they live in router.js / their own views — not in the new module).
_EXISTING_TAB_LABELS = [
    "Översikt", "Lägenheter", "Medlemmar", "Ekonomi", "Kalkyl",
    "Granskning", "Årsredovisning",
]

# Copy strings the NEW view module itself must carry. FIX-7 (screen T09):
# the decided-row chips `Godkänd` / `Förkastad` (FR-11 "decided rows show
# `Godkänd` / `Förkastad`"; Q11 lists them as chips) join the pin — the
# button labels Godkänn/Förkasta do not contain them (åä-suffix differs), so
# a view rendering "OK"/"Avslagen" chips can no longer stay green.
_NEW_FEATURE_COPY = _PINNED_COPY + ["Godkänd", "Förkastad"]
_PINNED_COPY = _PINNED_COPY + _EXISTING_TAB_LABELS

# FR-11 / P2P-4 (FIX-2, screen T09): the ROUTES hash order pinned by the
# §C-7 verbatim excerpt plus FR-11's APPEND rule — the seven existing tabs
# keep their exact ORDER and `moten` is the LAST entry (after
# arsredovisning).
_ROUTES_HASH_ORDER = [
    "oversikt", "enheter", "medlemmar", "ekonomi", "kalkyl",
    "granskning", "arsredovisning", "moten",
]

_QUOTED_IDS = [
    "moten",                     # the new hash route KEY (quoted contexts)
    "Möten och protokoll",       # the nav label in a quoted context (acceptance #10)
    "oversikt", "enheter", "medlemmar", "ekonomi", "kalkyl",
    "granskning", "arsredovisning",
]

_QUOTES = "'\"`"
_SCRIPT_SRC = re.compile(r"""<script[^>]*\bsrc\s*=\s*['"]([^'"]+)['"]""", re.I)
_MODULE_REF = re.compile(r"""(?:from\s+|import\s*\(\s*|import\s+)['"]([^'"]+)['"]""")


def _origin(url):
    p = urlparse(url)
    return (p.scheme, p.netloc)


def _quoted_occurrence(haystack, needle):
    return _quoted_index(haystack, needle) >= 0


def _quoted_index(haystack, needle):
    """First index at which needle occurs in a QUOTED context (same
    adjacency rule as before this repair: a quote char within two positions
    before or after), or -1. Import specifiers such as './views/moten.js'
    carry NO adjacent quote and never satisfy it — the FIX-2 ROUTES
    order-pin in g05 relies on that."""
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


def _reachable_js(api, base_url, max_modules=400):
    """(concatenated text, fetched-URL set) for GET / + every same-origin
    module reachable through ES-module import specifiers — no path guessing
    (T04 crawler idiom; session carries the door cookie)."""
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


def test_g05_spa_ships_moten_view_and_router_tab(api, base_url):
    """Covers FR-11 / acceptance #10 (content leg), strengthened per screen
    FIX-1/FIX-2/FIX-7. (i) GET /js/views/moten.js is served and contains
    every pinned Swedish copy string, INCLUDING the decided-row chips
    Godkänd/Förkastad; (ii) the module is REACHABLE in the crawl's own
    fetched set under its pinned filename (kills "registered nowhere");
    (iii) GET /js/router.js ITSELF — not the bundle at large — carries the
    new tab: hash 'moten' and the label Möten och protokoll in QUOTED
    contexts, and the seven existing hashes stay quoted AND their labels
    present there (acceptance #10's router pins are content pins on the
    served router.js: a label quoted in moten.js's own heading or a
    './moten.js' import specifier in another module no longer satisfies
    them); (iv) the quoted ROUTES entries appear in the pinned order — the
    seven existing then the appended moten entry (FR-11 APPEND-after-
    arsredovisning + P2P-4 keep-their-order; a content-position check, no
    longer a crawl limit)."""
    view = api.get("/js/views/moten.js")
    assert view.status_code == 200, (
        "FR-11: GET /js/views/moten.js not served (404 means missing/renamed "
        "module)")
    router = api.get("/js/router.js")
    assert router.status_code == 200, router.text

    bundle, seen = _reachable_js(api, base_url)
    assert any(u.endswith("/views/moten.js") for u in seen), (
        "acceptance #10: no fetched module URL ends /views/moten.js — the "
        "view module is missing, renamed, or never imported by the router; "
        "fetched: %r" % sorted(seen))

    missing_copy = [s for s in _PINNED_COPY if s not in bundle]
    assert not missing_copy, (
        "reachable SPA bundle is missing pinned copy strings: %r" % missing_copy)

    missing_ids = [s for s in _QUOTED_IDS
                   if not _quoted_occurrence(bundle, s)]
    assert not missing_ids, (
        "missing route/label identifiers in a quoted context (comments or "
        "prose do not satisfy these pins): %r" % missing_ids)

    # FIX-1 (screen T09): acceptance #10 pins these strings specifically in
    # GET /js/router.js. Run the same quoted-context rule against the served
    # router text, not just the crawled bundle — otherwise a tab registered
    # with a wrong label (label quoted only in moten.js's heading) or a view
    # imported by some OTHER module stays green.
    router_missing = [s for s in _QUOTED_IDS
                      if not _quoted_occurrence(router.text, s)]
    assert not router_missing, (
        "acceptance #10: the served router.js itself lacks these in a quoted "
        "context: %r" % router_missing)
    router_missing_labels = [s for s in _EXISTING_TAB_LABELS
                             if s not in router.text]
    assert not router_missing_labels, (
        "acceptance #10 / §C-7: the seven existing tab labels (verbatim in "
        "the pinned ROUTES excerpt, which lives in router.js) are no longer "
        "all present there: %r" % router_missing_labels)

    # FIX-2 (screen T09): FR-11 pins the route APPENDED at the end of ROUTES
    # (after arsredovisning) and P2P-4 pins the seven keeping their exact
    # order — no position was ever asserted, so inserting moten first stayed
    # green. First quoted occurrence of each hash must be strictly
    # increasing.
    order_pos = [_quoted_index(router.text, h) for h in _ROUTES_HASH_ORDER]
    assert all(p >= 0 for p in order_pos), (
        "a pinned ROUTES hash has no quoted occurrence in router.js: %r"
        % dict(zip(_ROUTES_HASH_ORDER, order_pos)))
    assert order_pos == sorted(order_pos) and \
        len(set(order_pos)) == len(order_pos), (
        "FR-11/P2P-4: the quoted ROUTES entries do not appear in the pinned "
        "order (seven existing tabs keep their order, moten is appended "
        "last): %r" % dict(zip(_ROUTES_HASH_ORDER, order_pos)))

    # The NEW view itself must carry the copy it renders (the seven existing
    # tab labels are BUNDLE pins, not copy this module owns).
    view_missing = [s for s in _NEW_FEATURE_COPY if s not in view.text]
    assert not view_missing, (
        "/js/views/moten.js itself lacks pinned copy: %r" % view_missing)


# --- P2P-3 — the new mutations respect the door gate --------------------------

def test_g06_motes_mutations_respect_the_door(api, motes):
    """Covers PASS_TO_PASS #3 (screen FIX-6): "the new /api/motes* mutations
    respect both [door-gate, demo guard] like every other route" — every
    other leg carries the armed cookie, so nothing ever tested the door.
    The door's ABSOLUTE status is not spec-pinned, so the pin is RELATIVE
    and derivable: WITHOUT the syrsan_door cookie, POST /api/motes must
    answer with the SAME status as the existing POST /api/members and both
    must FAIL (status >= 400, not succeed) — a motes router served ahead of
    the door gate cannot stay green through this. The rejection must also
    write nothing: the fresh-seed register stays empty."""
    naked = requests  # plain module-level client: no door cookie anywhere
    mote = naked.post(api.url("/api/motes"),
                      json={"datum": "2026-02-10", "amne": "Door-prov"},
                      timeout=15)
    member = naked.post(api.url("/api/members"),
                        json={"fornamn": "Dora", "efternamn": "Nakenson",
                              "inflyttad_date": "2026-01-01"},
                        timeout=15)
    assert mote.status_code == member.status_code, (
        "P2P-3: unauthenticated /api/motes must hit the door exactly like "
        "unauthenticated /api/members; got motes=%s vs members=%s"
        % (mote.status_code, member.status_code))
    assert mote.status_code >= 400, (
        "P2P-3: an unauthenticated mutation must FAIL the door, not succeed "
        "(got %s)" % mote.status_code)
    assert motes.list_motes().json() == {"items": []}, (
        "the door-rejected POST /api/motes must not have written a row")
