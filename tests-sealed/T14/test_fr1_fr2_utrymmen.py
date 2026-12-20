"""FR-1 / FR-2 — utrymmen: fresh-seed empties, create, dup-409 with BINARY
collation legs, pinned validation order (spec acceptance rows #1, #2, #3).

Fresh seed: the new tables exist but are EMPTY (FR-1: "the demo seed does NOT
create utrymme or bokning rows"; acceptance #1). Name identity is BINARY
collation — no COLLATE clause anywhere (P-5/Q6): case differences and
NFC/NFD differences are DIFFERENT names; only a byte-identical repeat 409s.
"""
import unicodedata

from t14_pins import (MSG_MAX_HELTAL, MSG_MAX_POS, MSG_NAMN_EMPTY, MSG_TYP,
                      detail, items, msg_duplicate)

U1 = {"namn": "Samlingslokalen", "typ": "samlingslokal", "max_deltagare": 60}


# --- acceptance #1: fresh seed is empty on every new surface -----------------

def test_fresh_seed_empty_lists_and_zero_surfaces(uth):
    """Covers acceptance #1 (FR-1, E9): both lists are {"items": []}, statistik
    is {"manad": …, "utrymmen": []} and a valid calendar window lists nothing."""
    r = uth.utrymmen()
    assert r.status_code == 200 and items(r) == [], r.text[:300]
    r = uth.bokningar()
    assert r.status_code == 200 and items(r) == [], r.text[:300]
    r = uth.statistik("2026-02")
    assert r.status_code == 200, r.text[:300]
    assert r.json() == {"manad": "2026-02", "utrymmen": []}, r.text[:300]
    r = uth.calendar("2026-02-01T00:00", "2026-02-02T00:00")
    assert r.status_code == 200 and items(r) == [], r.text[:300]


# --- acceptance #2: create + key set + ascending id order + same-typ OK -------

def test_create_utrymme_201_exact_keyset_and_list_order(uth):
    """Covers acceptance #2 (FR-2): POST → 201 with EXACTLY the four pinned keys,
    GET lists rows sorted by ascending id; multiple utrymmen of the SAME typ are
    fine — uniqueness is on namn ONLY (FR-2 tail)."""
    r = uth.post_utrymme(U1)
    assert r.status_code == 201, r.text[:300]
    row = r.json()
    assert set(row) == {"id", "namn", "typ", "max_deltagare"}, row
    assert row["namn"] == "Samlingslokalen" and row["typ"] == "samlingslokal"
    assert row["max_deltagare"] == 60 and isinstance(row["max_deltagare"], int)
    u2 = uth.utrymme_ok("Gästparkeringen", typ="gästparkering", max_deltagare=8)
    # same typ as U1 again — only namn is unique:
    u3 = uth.utrymme_ok("Stora salen", typ="samlingslokal", max_deltagare=100)
    rows = items(uth.utrymmen())
    assert [x["id"] for x in rows] == sorted(x["id"] for x in rows), rows
    assert [x["id"] for x in rows] == [row["id"], u2["id"], u3["id"]], rows
    for x in rows:
        assert set(x) == {"id", "namn", "typ", "max_deltagare"}, x


# --- acceptance #2: dup 409 + BINARY collation legs (P-5, Q6, E8) ------------

def test_duplicate_namn_409_verbatim_message(uth):
    """Covers acceptance #2 (FR-2 (5), P-5): a byte-identical repeat answers 409
    {"detail": "namn <Namn> finns redan"} — the value interpolated verbatim,
    mirroring the existing beteckning-duplicate idiom."""
    uth.utrymme_ok("Samlingslokalen")
    r = uth.post_utrymme(U1)
    assert r.status_code == 409, (r.status_code, r.text[:300])
    assert detail(r) == msg_duplicate("Samlingslokalen"), r.text[:300]


def test_namn_identity_is_binary_case_and_codepoint_exact(uth):
    """Covers acceptance #2 / E8 (P-5, Q6): 'samlingslokalen' after
    'Samlingslokalen' is a DIFFERENT name → 201 (case-sensitive); NFC
    'Gästparkeringen' and its NFD decomposition are DIFFERENT names → both 201
    (code-point exact, BINARY collation, no COLLATE anywhere); the only 409 is
    the byte-identical repeat."""
    uth.utrymme_ok("Samlingslokalen")
    r = uth.post_utrymme({"namn": "samlingslokalen", "typ": "samlingslokal",
                          "max_deltagare": 5})
    assert r.status_code == 201, (r.status_code, r.text[:300])

    namn_nfc = unicodedata.normalize("NFC", "Gästparkeringen")
    namn_nfd = unicodedata.normalize("NFD", "Gästparkeringen")
    assert namn_nfc != namn_nfd  # the two spellings differ at the code-point level
    a = uth.utrymme_ok(namn_nfc, typ="gästparkering", max_deltagare=8)
    b = uth.post_utrymme({"namn": namn_nfd, "typ": "gästparkering", "max_deltagare": 8})
    assert b.status_code == 201, (b.status_code, b.text[:300])
    assert b.json()["id"] != a["id"], "NFD form must be a SECOND row (code-point exact)"
    # echo verbatim, no normalization of the stored string:
    assert b.json()["namn"] == namn_nfd
    # the byte-identical repeat of the NFC form is the one that 409s:
    dup = uth.post_utrymme({"namn": namn_nfc, "typ": "gästparkering", "max_deltagare": 8})
    assert dup.status_code == 409, (dup.status_code, dup.text[:300])
    assert detail(dup) == msg_duplicate(namn_nfc), dup.text[:300]


# --- acceptance #3: pinned validation order + strict words -------------------

def test_validation_order_first_failure_only(uth):
    """Covers acceptance #3 (FR-2 pinned order): the mixed-invalid body
    {"namn": "  ", "typ": "lokal", "max_deltagare": 0} raises the FIRST failing
    check only → 422 "namn får inte vara tomt"; whitespace-only (spaces, tab)
    counts as blank."""
    r = uth.post_utrymme({"namn": "  ", "typ": "lokal", "max_deltagare": 0})
    assert r.status_code == 422, (r.status_code, r.text[:300])
    assert detail(r) == MSG_NAMN_EMPTY, r.text[:300]
    r = uth.post_utrymme({"namn": "\t ", "typ": "samlingslokal", "max_deltagare": 5})
    assert r.status_code == 422 and detail(r) == MSG_NAMN_EMPTY, r.text[:300]


def test_typ_strict_lowercase_and_max_deltagare_numeric_checks(uth):
    """Covers acceptance #3 (FR-2 (2)(3)(4)): typ matching is case-sensitive
    exact-lowercase ('Samlingslokal' capital → the pinned typ message);
    max_deltagare 60.5 → "måste vara ett heltal"; 0 and −5 → "måste vara
    större än 0"; the integer-valued float 60.0 IS accepted and stored as 60
    ('60' and '60.0' are the same integer-valued JSON number, FR-2)."""
    r = uth.post_utrymme({"namn": "Lokalen", "typ": "Samlingslokal", "max_deltagare": 10})
    assert r.status_code == 422, (r.status_code, r.text[:300])
    assert detail(r) == MSG_TYP, r.text[:300]

    r = uth.post_utrymme({"namn": "Lokalen", "typ": "samlingslokal", "max_deltagare": 60.5})
    assert r.status_code == 422 and detail(r) == MSG_MAX_HELTAL, r.text[:300]
    r = uth.post_utrymme({"namn": "Lokalen", "typ": "samlingslokal", "max_deltagare": -5})
    assert r.status_code == 422 and detail(r) == MSG_MAX_POS, r.text[:300]
    r = uth.post_utrymme({"namn": "Lokalen", "typ": "samlingslokal", "max_deltagare": 0})
    assert r.status_code == 422 and detail(r) == MSG_MAX_POS, r.text[:300]

    r = uth.post_utrymme({"namn": "Lokalen", "typ": "samlingslokal", "max_deltagare": 60.0})
    assert r.status_code == 201, (r.status_code, r.text[:300])
    assert r.json()["max_deltagare"] == 60, r.text[:300]
    # all three lowercase typ words are the accepted vocabulary (FR-1 DDL):
    for i, typ in enumerate(("samlingslokal", "gästparkering", "groventre")):
        ok = uth.post_utrymme({"namn": f"T{typ}{i}", "typ": typ, "max_deltagare": 1})
        assert ok.status_code == 201, (typ, ok.status_code, ok.text[:200])


def test_missing_required_key_default_422_shape(uth):
    """Covers acceptance #3 tail (FR-2): missing a required KEY entirely yields
    the FastAPI DEFAULT 422 body {"detail": [...]} (a list), identical to the
    existing endpoints — NOT the pinned Swedish string shape."""
    r = uth.post_utrymme({"namn": "Utan typ"})
    assert r.status_code == 422, (r.status_code, r.text[:300])
    body = r.json()
    assert isinstance(body.get("detail"), list), body


# --- FIX-5: the remaining pinned first-failure-wins flips of FR-2 order 1..5,
# plus the "stored and echoed verbatim, no trimming" clause --------------------

def test_validation_order_typ_before_numeric_heltal_before_positive(uth):
    """Covers FR-2's pinned order clause "the FIRST failing check raises" on
    the two flips acceptance #3 left unproven (screening FIX-5):
    (2) before (3/4): typ "lokal" AND max_deltagare 60.5 (both invalid) → the
        pinned TYPE message, never the heltal one;
    (3) before (4): max_deltagare −2.5 is BOTH not integer-valued (3) and ≤ 0
        (4) — the pinned order answers "måste vara ett heltal" (an
        implementation checking ≤ 0 first answers "större än 0" here)."""
    r = uth.post_utrymme({"namn": "Lokalen", "typ": "lokal", "max_deltagare": 60.5})
    assert r.status_code == 422, (r.status_code, r.text[:300])
    assert detail(r) == MSG_TYP, (
        "FR-2 order: (2) typ must raise before (3)(4); got %s" % r.text[:300])
    r = uth.post_utrymme({"namn": "Lokalen", "typ": "samlingslokal", "max_deltagare": -2.5})
    assert r.status_code == 422 and detail(r) == MSG_MAX_HELTAL, (
        "FR-2 order: (3) heltal must raise before (4) positive; got %s" % r.text[:300])


def test_namn_stored_and_echoed_verbatim_no_trimming(uth):
    """Covers FR-2's pin "`namn` is stored and echoed verbatim (no trimming …
    no case folding, no Unicode normalization)" (screening FIX-5): the value
    " Stora salen " is non-blank (passes (1), which only refuses
    empty/whitespace-ONLY), so it is ACCEPTED and echoed byte-for-byte — a
    trimming implementation returns "Stora salen" and stays green on every
    other leg in the suite. The stored row comes back byte-equal from POST
    and from GET alike."""
    spaced = " Stora salen "
    r = uth.post_utrymme({"namn": spaced, "typ": "samlingslokal", "max_deltagare": 100})
    assert r.status_code == 201, (r.status_code, r.text[:300])
    assert r.json()["namn"] == spaced, (r.json()["namn"], "echo must be byte-equal")
    rows = items(uth.utrymmen())
    assert any(row["namn"] == spaced for row in rows), (
        "stored namn must be byte-equal to the POSTed value; got %r" % (rows,))
