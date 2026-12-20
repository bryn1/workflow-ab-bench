"""The malformed-input battery (A-15/E8): belopp_ore type discipline (bool
is NOT an int, 100.0 is NOT an int, 0 and -100 are below the 1-öre floor),
the ts shape battery beyond the real-calendar legs (separators, offsets,
fractional seconds, non-strings), non-object bodies against check 0, and the
NFD/case word battery against FR-5 — every one a pinned 400, NONE of them
recording a row or consuming an id. Covers FR-4, FR-5, FR-6, FR-10, A-14,
A-15, E8, E10, Q1, Q7."""

from conftest import (ERR_BELOPP, ERR_BETALNING, ERR_KROPPEN, ERR_TS, ERR_TYP,
                      NFD_MARKER, WORD_FORSALJNING_UTF8)

VALID_TS = "2026-05-01T09:00:00"


def test_e8_belopp_ore_type_discipline(srv):
    """Covers FR-4, FR-10, A-15, E8, Q1 — belopp_ore must be a JSON integer
    ≥ 1: true and false are NOT integers (the bool-is-int trap pinned away
    by Q1), 100.0 is float not int, "100" is a string, 0 fails the floor and
    -100 too; each → 400 with the pinned belopp copy (parsed + raw bytes —
    the ö is C3 B6). Ledger stays empty throughout."""
    for bad in (True, False, 100.0, "100", 0, -100, None, [1], {"n": 1}, 0.5):
        r = srv.kvitta({"typ": "försäljning", "belopp_ore": bad,
                        "betalning": "kort", "ts": VALID_TS})
        srv.expect_bytes(r, 400, ERR_BELOPP)
    assert srv.kvitton_json() == [], "E8: the belopp battery recorded something"
    # Sanity that the harness itself is green: the same body with a real int passes.
    assert srv.sale(100, "kontant", VALID_TS).status_code == 201


def test_e8_ts_shape_battery(srv):
    """Covers FR-6, FR-10, A-15, E8 — ts must match the pinned shape exactly
    and NOTHING else: space separator, T without seconds, missing date,
    trailing Z, UTC offset, fractional seconds, epoch int, null, empty
    string, one lowercase-T variant and the trailing-newline twin (FIX-3:
    re.match's $ matches before a final newline, so a `$`-anchored shape
    check silently accepts "…:00\\n" — FR-6's exact match does not; the typ
    battery already carries "försäljning\\n") each → 400 with the pinned ts
    copy (parsed + raw bytes). The ledger records only the positive
    control."""
    for bad in ("2026-03-09 10:00:00", "2026-03-09T10:00", "2026-03-09",
                "2026-03-09T10:00:00Z", "2026-03-09T10:00:00+02:00",
                "2026-03-09T10:00:00.500", "2026-03-09t10:00:00",
                "2026-3-9T10:00:00", "2026-05-01T09:00:00\n",
                1772867105, None, "", "          "):
        r = srv.kvitta({"typ": "försäljning", "belopp_ore": 100,
                        "betalning": "kort", "ts": bad})
        srv.expect_bytes(r, 400, ERR_TS)
    assert srv.kvitton_json() == [], "FR-6: shape battery recorded something"
    assert srv.sale(100, "kontant", VALID_TS).status_code == 201


def test_e8_non_object_bodies_check0(srv):
    """Covers FR-10, A-15, E8 — check 0 owns unparseable and non-object
    bodies: "not json", [1,2], a bare string, a bare number, "null" and the
    empty body are each 400 with the pinned kroppen copy (parsed + raw
    bytes). They are format failures before any field is even looked at: a
    body with EVERY field invalid still answers kroppen (check 0 before 1)."""
    for raw in (b"not json", b"[1,2]", b'"kvitto"', b"42", b"null", b""):
        r = srv.post("/api/kvitton", data=raw)
        srv.expect_bytes(r, 400, ERR_KROPPEN)
    r = srv.post("/api/kvitton", data=b'["all", "invalid"]')
    srv.expect_bytes(r, 400, ERR_KROPPEN)
    assert srv.kvitton_json() == []


def test_e10_word_case_and_nfd_battery(srv):
    """Covers FR-5, FR-10, A-14, E10, Q7 — wire words are byte-exact,
    case-sensitive NFC with NO normalization anywhere: the NFD sale word
    (letter o + combining diaeresis U+0308 where ö should be) is NOT a word,
    and capitalized variants ("Retur", "Sälj", "Kort", "Swish", "KONTANT"),
    padded/empty strings are not words either — each typ offender → 400
    pinned typ copy, each betalning offender → 400 pinned betalning copy
    (parsed + raw NFC bytes; the refusal itself never echoes decomposed
    bytes). The suite sends these as RAW UTF-8 bytes (never \\u escapes), so
    an implementation that "helpfully" NFC-normalizes requests would wrongly
    accept the NFD leg and fail here (Q7); nothing is recorded. The positive
    control proves the NFC word posts 201 and is echoed as raw NFC bytes."""
    nfd_forsaljning = "fo\u0308rsaljfning"          # o + combining diaeresis: not the word
    nfd_half = "fo\u0308rs\u00e4ljning"             # one ö decomposed, one composed: not the word either
    nfd_full = "fo\u0308rsa\u0308ljning"            # fully decomposed form: not the word
    for bad_typ in (nfd_half, nfd_full, nfd_forsaljning, "Retur", "Sälj", "SÄLJ",
                    "försäljning ", " SALU", "försäljning\n", ""):
        r = srv.kvitta({"typ": bad_typ, "belopp_ore": 100,
                        "betalning": "kontant", "ts": VALID_TS})
        srv.expect_bytes(r, 400, ERR_TYP)
        assert NFD_MARKER not in r.content, \
            "Q7: the typ-refusal response itself must not echo decomposed bytes: {!r}".format(r.content[:300])
    for bad_bet in ("Kort", "Swish", "KONTANT", "klarna", "kort ", ""):
        r = srv.kvitta({"typ": "försäljning", "belopp_ore": 100,
                        "betalning": bad_bet, "ts": VALID_TS})
        srv.expect_bytes(r, 400, ERR_BETALNING)
    assert srv.kvitton_json() == [], "FR-5: a word battery entry was accepted"

    ok = srv.sale(100, "kontant", VALID_TS)  # NFC positive control
    assert ok.status_code == 201
    assert ok.json()["typ"] == "försäljning"
    assert WORD_FORSALJNING_UTF8 in ok.content, \
        "E10: success response must echo the NFC word as raw bytes, got {!r}".format(ok.content[:300])
    assert NFD_MARKER not in ok.content
