"""POST /api/lån/<id>/returnera: the byte-exact return, the double-return
409, and the pinned FR-16 ladder order (id 400 → underlag/datum 400 → 404 →
409). Covers FR-14, FR-16, FR-4, A-5, A-6."""

from conftest import (ERR_DATUM, ERR_ID, ERR_LAN_404, ERR_LAN_404_UTF8,
                      ERR_RETURNED, ERR_RETURNED_UTF8, ERR_UNDERLAG)

# Byte-exact A-5 return literal, Swedish key bytes pinned explicitly
# (å = C3 A5, ö = C3 B6, ä = C3 A4) with a str-parity self-check.
EXACT_RETURN_1 = (b'{"id": 1, "bok_id": 1, "medlem_id": 1, '
                  b'"utl\xc3\xa5nad_datum": "2027-12-28", "f\xc3\xb6rfallodatum": "2028-01-25", '
                  b'"status": "avslutad", "\xc3\xa5terl\xc3\xa4mnad_datum": "2028-02-01"}')
assert EXACT_RETURN_1 == (
    '{"id": 1, "bok_id": 1, "medlem_id": 1, '
    '"utlånad_datum": "2027-12-28", "förfallodatum": "2028-01-25", '
    '"status": "avslutad", "återlämnad_datum": "2028-02-01"}').encode("utf-8"), \
    "suite self-check: EXACT_RETURN_1 bytes must be the NFC UTF-8 form of the pinned literal"


def _one_loan(srv):
    srv.add_bok("Sommarvinter", "978-1-11-111111-1", 2)
    srv.add_medlem("Tora")
    return srv.make_lan(1, 1, "2027-12-28")


def test_a5_return_200_byte_exact_and_frees_copy(srv):
    """Covers FR-16, FR-14, A-5 — POST /api/lån/1/returnera
    {"återlämnad_datum":"2028-02-01"} answers 200 with the byte-exact updated
    lån object (status "avslutad", återlämnad_datum set, every other field
    unchanged) and frees one copy: the bok's tillgangliga goes up by one."""
    lan = _one_loan(srv)
    assert lan["status"] == "aktiv" and srv.bok_json(1)["tillgangliga"] == 1
    r = srv.returnera(1, "2028-02-01")
    assert r.status_code == 200, "A-5: returnera got {} ({!r})".format(r.status_code, r.text[:200])
    srv.expect_json_ct(r)
    assert r.content == EXACT_RETURN_1, \
        "A-5: return body {!r} != byte-exact {!r}".format(r.content, EXACT_RETURN_1)
    assert srv.bok_json(1)["tillgangliga"] == 2, \
        "FR-14: the returned copy must be free again on the bok object"


def test_a6_double_return_409_changes_nothing(srv):
    """Covers FR-16, A-6 — a second POST /api/lån/1/returnera (any valid
    date, any later date) answers 409 {"error": "lånet är redan återlämnat"}
    with the NFC bytes on the wire, and GET /api/lån afterwards is
    byte-identical to before the refused attempt — repeated returns change
    nothing (not even återlämnad_datum)."""
    _one_loan(srv)
    assert srv.returnera(1, "2028-02-01").status_code == 200
    before = srv.get("/api/lån")

    for second_date in ("2028-03-01", "2028-02-01"):
        srv.expect_bytes(srv.returnera(1, second_date), 409, ERR_RETURNED, wire=ERR_RETURNED_UTF8)
    after = srv.get("/api/lån")
    assert (after.status_code, after.content) == (before.status_code, before.content), \
        "A-6: the repeated return changed GET /api/lån: {!r} vs {!r}".format(
            before.content[:200], after.content[:200])


def test_returnera_ladder_order(srv):
    """Covers FR-16, FR-4 — the pinned ladder decides in order: a malformed
    id segment answers 400 "ogiltigt id" even with a perfectly valid body
    (and even for a nonexistent loan); with a well-formed but unknown loan
    id, the SHAPE 400s still come first — missing field → 400 "ogiltigt
    underlag", non-string field → 400 "ogiltigt underlag", unparseable
    string → 400 "ogiltigt datum" — and only a fully valid body reaches the
    404 "lånet finns inte" (raw wire b"l\\xc3\\xa5net finns inte"). The 409
    class is exercised by test_a6 (existing + avslutad only)."""
    _one_loan(srv)
    good = {"återlämnad_datum": "2028-02-05"}

    # (1) manual-400 id class, body validity irrelevant (Q6).
    for seg in ("abc", "0", "-3", "1.5", "01"):
        r = srv.post("/api/lån/{}/returnera".format(seg), json=good)
        srv.expect_bytes(r, 400, ERR_ID)

    # (2) shape 400 beats existence 404 on an unknown loan id.
    srv.expect_bytes(srv.post("/api/lån/999/returnera", json={}), 400, ERR_UNDERLAG)
    srv.expect_bytes(srv.post("/api/lån/999/returnera", json={"återlämnad_datum": 20280205}),
                     400, ERR_UNDERLAG)
    srv.expect_bytes(srv.post("/api/lån/999/returnera", data=b"not json"), 400, ERR_UNDERLAG)
    # (3) date shape also beats existence.
    srv.expect_bytes(srv.post("/api/lån/999/returnera", json={"återlämnad_datum": "2026-02-29"}),
                     400, ERR_DATUM)
    # (4) existence 404 last of the ladder's lower rungs.
    srv.expect_bytes(srv.post("/api/lån/999/returnera", json=good), 404, ERR_LAN_404,
                     wire=ERR_LAN_404_UTF8)

    # Non-string field on an EXISTING aktiv loan is still a shape 400, never
    # a 200/409 — and the loan stays aktiv (nothing changed).
    srv.expect_bytes(srv.post("/api/lån/1/returnera", json={"återlämnad_datum": None}),
                     400, ERR_UNDERLAG)
    assert srv.lan_list_json()[0]["status"] == "aktiv", \
        "FR-16: a shape-400 return must leave the loan aktiv"
