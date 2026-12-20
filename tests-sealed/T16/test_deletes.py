"""The DELETE ladders for böcker and medlemmar (409 while anything is out,
204 + no body otherwise, history kept) and the shape-before-existence rule
on both delete routes. Covers FR-9, FR-11, FR-4, A-8, A-9, FR-2."""

from conftest import (ERR_BOK_404, ERR_BOK_UTLANAD, ERR_BOK_UTLANAD_UTF8,
                      ERR_ID, ERR_MEDLEM_404, ERR_MEDLEM_LAN, ERR_MEDLEM_LAN_UTF8)


def test_a8_bok_delete_ladder(srv):
    """Covers FR-9, A-8 — while ANY aktiv loan references the bok,
    DELETE answers 409 {"error": "boken är utlånad"} with the pinned NFC
    bytes b"boken \\xc3\\xa4r utl\\xc3\\xa5nad" on the wire and the bok
    stays; return the loan, DELETE answers 204 with NO body; GET the id
    → 404 "boken finns inte"; a second DELETE → 404 and removes nothing
    more; GET /api/lån still lists the avslutade loan with its historical
    bok_id (avslutade loans keep their bok reference)."""
    srv.add_bok("Röd", "del1", 1)   # bok 1 — stays
    srv.add_bok("Blå", "del2", 1)    # bok 2 — the ladder subject
    srv.add_medlem("Tora")
    lan = srv.make_lan(2, 1, "2028-01-01")

    r = srv.delete("/api/böcker/2")
    srv.expect_bytes(r, 409, ERR_BOK_UTLANAD, wire=ERR_BOK_UTLANAD_UTF8)
    assert srv.bok_json(2)["id"] == 2, "FR-9: a 409 delete must remove nothing"

    assert srv.returnera(lan["id"], "2028-01-05").status_code == 200
    d = srv.delete("/api/böcker/2")
    assert d.status_code == 204, "FR-9: expected 204, got {}".format(d.status_code)
    assert d.content == b"", "FR-2: a 204 response must have no body"

    srv.expect_bytes(srv.get("/api/böcker/2"), 404, ERR_BOK_404)
    d2 = srv.delete("/api/böcker/2")
    assert d2.status_code == 404, "FR-9: a second DELETE removes nothing (404), got {}".format(d2.status_code)
    srv.expect_bytes(d2, 404, ERR_BOK_404)
    assert [b["id"] for b in srv.bok_json()] == [1], "FR-9: only bok 1 remains"

    hist = srv.lan_list_json()
    assert len(hist) == 1 and hist[0]["bok_id"] == 2 and hist[0]["status"] == "avslutad", \
        "FR-9: avslutade loans keep their historical bok_id in GET /api/lån, got {!r}".format(hist)


def test_a9_medlem_delete_ladder(srv):
    """Covers FR-11, A-9 — a medlem with two aktiv lån refuses DELETE with
    409 {"error": "medlemmen har lån"} (wire b"medlemmen har l\\xc3\\xa5n");
    after both returns DELETE answers 204 with no body, the GET list drops
    the member, and GET /api/lån keeps the avslutade lån as history with
    the deleted medlem_id. A fresh member with only avslutade history is
    likewise deletable (the ladder counts AKTIVA loans only)."""
    srv.add_bok("Para", "mdel", 2)
    srv.add_medlem("Daga")
    l1 = srv.make_lan(1, 1, "2028-01-01")
    l2 = srv.make_lan(1, 1, "2028-01-02")

    r = srv.delete("/api/medlemmar/1")
    srv.expect_bytes(r, 409, ERR_MEDLEM_LAN, wire=ERR_MEDLEM_LAN_UTF8)
    assert len(srv.medlemmar_json()) == 1, "FR-11: a 409 delete must remove nothing"

    assert srv.returnera(l1["id"], "2028-02-01").status_code == 200
    r = srv.delete("/api/medlemmar/1")
    assert r.status_code == 409, \
        "FR-11/A-9: one remaining aktiv loan must still refuse (409), got {}".format(r.status_code)
    assert srv.returnera(l2["id"], "2028-02-02").status_code == 200
    d = srv.delete("/api/medlemmar/1")
    assert d.status_code == 204 and d.content == b"", \
        "FR-11: after returning everything, DELETE must be 204 + no body, got {}".format(d.status_code)

    assert srv.medlemmar_json() == [], "FR-11: the list must drop the member"
    hist = srv.lan_list_json()
    assert [x["status"] for x in hist] == ["avslutad", "avslutad"] and \
        all(x["medlem_id"] == 1 for x in hist), \
        "FR-11: avslutade lån survive as history: {!r}".format(hist)


def test_delete_shape_before_existence(srv):
    """Covers FR-4, FR-9, FR-11, A-16 — on both delete routes the manual
    id 400 is decided BEFORE existence: DELETE /api/böcker/abc and
    DELETE /api/medlemmar/0 answer 400 "ogiltigt id" although no such id
    exists, while well-formed unknown positives answer the 404 copy of
    their route ("boken finns inte", "medlemmen finns inte")."""
    for path in ("/api/böcker/abc", "/api/böcker/0", "/api/medlemmar/abc", "/api/medlemmar/0"):
        r = srv.delete(path)
        srv.expect_bytes(r, 400, ERR_ID)
    srv.expect_bytes(srv.delete("/api/böcker/55"), 404, ERR_BOK_404)
    srv.expect_bytes(srv.delete("/api/medlemmar/55"), 404, ERR_MEDLEM_404)
