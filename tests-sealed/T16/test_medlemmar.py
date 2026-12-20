"""POST /api/medlemmar body violations and the absence of any name-
uniqueness rule. Covers FR-10, A-2, Q2."""

from conftest import ERR_UNDERLAG


def test_fr10_medlem_body_400s_and_no_name_uniqueness(srv):
    """Covers FR-10 — missing, empty-string and non-string namn each answer
    400 {"error": "ogiltigt underlag"} and create nothing (list stays b"[]"
    through the battery, including a non-JSON body); NO name-uniqueness
    rule exists — two members both named "Tora" are created as independent
    rows ids 1 and 2, and the GET list keeps ascending order with both."""
    for body in ({}, {"namn": ""}, {"namn": 5}, {"namn": None}, {"namn": ["Tora"]}):
        srv.expect_bytes(srv.post("/api/medlemmar", json=body), 400, ERR_UNDERLAG)
    srv.expect_bytes(srv.post("/api/medlemmar", data=b"{not-members"), 400, ERR_UNDERLAG)
    assert srv.get("/api/medlemmar").content == b"[]", \
        "FR-10: a body violation must create nothing: {!r}".format(srv.get("/api/medlemmar").content[:120])

    a = srv.add_medlem("Tora")
    b = srv.add_medlem("Tora")
    assert a["id"] == 1 and b["id"] == 2 and a["namn"] == b["namn"] == "Tora", \
        "FR-10: no name-uniqueness rule — got {!r} {!r}".format(a, b)
    assert srv.medlemmar_json() == [{"id": 1, "namn": "Tora"}, {"id": 2, "namn": "Tora"}], \
        "FR-11: GET /api/medlemmar {!r}".format(srv.medlemmar_json())
