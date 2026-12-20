"""Raw-byte wire legs: 4xx error bodies carry unescaped UTF-8 NFC (FIX-3).

The acceptance-table preamble pins every 4xx error string "byte-exact as
pinned below (Swedish characters are UTF-8, NFC)". assert_err compares the
PARSED dict, so a json.dumps(ensure_ascii=True) implementation — "namn
m\u00e5ste…" on the wire — passes every value-level assertion while the wire
bytes are NOT the pinned UTF-8. This file mirrors the T05 raw-leg idiom
(test_entries_exits.py: b"Garaget \xc3\xa4r fullt" in r.content): positive
containment of the raw bytes per error family, a negative check that no
backslash-u escape sequence is on the wire, and byte-literal pins incl. the
U+2013 EN DASH of ERR_TID (00:00–23:59, E2 80 93 — not a hyphen).

Rows: cross-cutting (acceptance preamble) over P-3..P-23 bodies.
"""

from conftest import (ERR_AS_OF, ERR_BUTIK, ERR_DATUM, ERR_DUPT, ERR_DUP,
                      ERR_HALVA, ERR_HITTAS, ERR_NAMN, ERR_ORDER, ERR_STANGD_TIDER,
                      ERR_TID, ERR_TYP, ERR_UID, ERR_VD, ERR_VECKA, assert_err)


def test_every_4xx_family_answers_raw_utf8_bytes(srv):
    """FIX-3: one raw-containment leg PER ERROR FAMILY — the pinned string's
    UTF-8 NFC bytes must appear verbatim in the response body bytes, and the
    body must contain no backslash-u escape (the ensure_ascii signature)."""
    sid = srv.add_store("Kolonialen")["id"]
    srv.add_undantag(sid, {"datum": "2026-01-06", "typ": "stängd"})
    legs = (
        ("namn 400 (FR-6)", 400, ERR_NAMN,
         lambda: srv.post("/api/butiker", json={})),
        ("dup-namn 409 (FR-5)", 409, ERR_DUP,
         lambda: srv.post("/api/butiker", json={"namn": "Kolonialen"})),
        ("butik 404 (FR-4)", 404, ERR_BUTIK,
         lambda: srv.get("/api/butiker/999")),
        ("veckodag 400 (FR-10)", 400, ERR_VD,
         lambda: srv.put("/api/butiker/{}/oppettider/Måndag".format(sid), json={"intervall": []})),
        ("tid-shape 400 (FR-11)", 400, ERR_TID,
         lambda: srv.put("/api/butiker/{}/oppettider/måndag".format(sid),
                         json={"intervall": [{"fran": "7:00", "till": "12:00"}]})),
        ("ordning 400 (FR-11)", 400, ERR_ORDER,
         lambda: srv.put("/api/butiker/{}/oppettider/måndag".format(sid),
                         json={"intervall": [{"fran": "17:00", "till": "09:00"}]})),
        ("halva 400 (FR-14)", 400, ERR_HALVA,
         lambda: srv.post("/api/butiker/{}/undantag".format(sid),
                          json={"datum": "2026-01-20", "typ": "öppen", "fran": "10:00"})),
        ("stängd-tider 400 (FR-14)", 400, ERR_STANGD_TIDER,
         lambda: srv.post("/api/butiker/{}/undantag".format(sid),
                          json={"datum": "2026-01-21", "typ": "stängd", "fran": "10:00"})),
        ("datum 400 (FR-15)", 400, ERR_DATUM,
         lambda: srv.post("/api/butiker/{}/undantag".format(sid),
                          json={"datum": "2026-02-30", "typ": "öppen"})),
        ("typ 400 (FR-15)", 400, ERR_TYP,
         lambda: srv.post("/api/butiker/{}/undantag".format(sid),
                          json={"datum": "2026-01-22", "typ": "oppet"})),
        ("dup-datum 409 (FR-16)", 409, ERR_DUPT,
         lambda: srv.post("/api/butiker/{}/undantag".format(sid),
                          json={"datum": "2026-01-06", "typ": "öppen"})),
        ("undantag-uid 404 (FR-17)", 404, ERR_UID,
         lambda: srv.delete("/api/butiker/{}/undantag/999".format(sid))),
        ("as_of 400 (FR-22)", 400, ERR_AS_OF,
         lambda: srv.get("/api/butiker/{}/oppet".format(sid))),
        ("vecka 400 (FR-23)", 400, ERR_VECKA,
         lambda: srv.get("/api/butiker/{}/vecka?vecka=2025-W53".format(sid))),
        ("hittas 404 (FR-25)", 404, ERR_HITTAS,
         lambda: srv.get("/api/okänd")),
    )
    for why, code, msg, call in legs:
        r = call()
        assert r.status_code == code, "{}: expected {} got {}".format(why, code, r.status_code)
        assert r.json() == {"error": msg}, "{}: parsed body differs from pin".format(why)
        assert msg.encode("utf-8") in r.content, \
            ("preamble byte-exact/NFC: {} answer carries no raw UTF-8 bytes of the pinned "
             "string (ensure_ascii escaping?): raw body {!r}".format(why, r.content))
        assert b"\\u" not in r.content, \
            "{}: backslash-u escape sequence on the wire — body is not raw UTF-8: {!r}".format(why, r.content)


def test_pinned_literal_bytes_on_wire_incl_en_dash(srv):
    """FIX-3 flagship byte literals (T05 idiom, verbatim \\x pins): the ERR_NAMN
    400 carries å/ä as C3 A5/C3 A4 and the ERR_TID 400 carries the U+2013 EN
    DASH of "(00:00–23:59)" as E2 80 93 — not \\u escapes, not a hyphen.
    Self-checked: each literal is the UTF-8 NFC encoding of the pinned
    constant, so a drift in either the test literal or the conftest pin fails."""
    sid = srv.add_store("Kolonialen")["id"]
    LIT_NAMN = b"namn m\xc3\xa5ste vara en icke-tom str\xc3\xa4ng"
    assert LIT_NAMN == ERR_NAMN.encode("utf-8"), "literal must be the NFC bytes of ERR_NAMN"
    r = srv.post("/api/butiker", json={})
    assert_err(r, 400, ERR_NAMN, "preamble: ERR_NAMN literal leg")
    assert LIT_NAMN in r.content, \
        "preamble: å/ä must be UTF-8 bytes C3 A5/C3 A4 on the wire, raw body {!r}".format(r.content)

    LIT_TID = b"tid m\xc3\xa5ste vara HH:MM (00:00\xe2\x80\x9323:59) eller 24:00 som intervallets slut"
    assert LIT_TID == ERR_TID.encode("utf-8"), "literal must be the NFC bytes of ERR_TID (U+2013 = E2 80 93)"
    r = srv.put("/api/butiker/{}/oppettider/måndag".format(sid),
                json={"intervall": [{"fran": "7:00", "till": "12:00"}]})
    assert_err(r, 400, ERR_TID, "preamble: ERR_TID literal leg")
    assert LIT_TID in r.content, \
        "preamble: the en dash U+2013 must be E2 80 93 on the wire, raw body {!r}".format(r.content)
    assert b"(00:00\\u2013" not in r.content and b"(00:00-" not in r.content, \
        "ERR_TID en dash reached the wire escaped or hyphen-mutated: {!r}".format(r.content)
