"""Member CRUD: creation, listing, duplicates, invalid names, deletion rules."""


def test_fr3_fr4_create_and_list_members(srv):
    """Covers FR-3, FR-4, FR-1, FR-2.

    FR-4 first leg: [] before any member exists. Then POST two members
    (201, server-assigned positive ints) and GET lists them ascending.
    """
    empty = srv.get("/api/members")
    assert empty.status_code == 200
    assert empty.headers["content-type"].startswith("application/json")
    assert empty.json() == []

    r1 = srv.post("/api/members", json={"name": "Alice"})
    assert r1.status_code == 201
    assert r1.headers["content-type"].startswith("application/json")
    # Create bodies checked per key (MC 13495 P3): the spec names the keys
    # but does not forbid extras; GET listings below stay exact per FR-4.
    b1 = r1.json()
    assert b1["id"] == 1 and b1["name"] == "Alice"

    r2 = srv.post("/api/members", json={"name": "Bo"})
    assert r2.status_code == 201
    b2 = r2.json()
    assert b2["id"] == 2 and b2["name"] == "Bo"

    listing = srv.get("/api/members")
    assert listing.status_code == 200
    assert listing.json() == [{"id": 1, "name": "Alice"}, {"id": 2, "name": "Bo"}]


def test_fr5_duplicate_name_conflict(srv):
    """Covers FR-5, EB-2.

    Same letters different case, or extra surrounding whitespace, is the same
    housemate: 409, and GET /api/members is unchanged (first spelling wins).
    """
    assert srv.post("/api/members", json={"name": "Bo"}).status_code == 201

    for dupe in ("bo", "BO ", "  Bo", "bO"):
        r = srv.post("/api/members", json={"name": dupe})
        assert r.status_code == 409, "duplicate {!r} not refused".format(dupe)
        assert r.headers["content-type"].startswith("application/json")

    assert srv.get("/api/members").json() == [{"id": 1, "name": "Bo"}]


def test_fr6_invalid_name_rejected(srv):
    """Covers FR-6, EB-2-adjacent negatives.

    Missing, empty, whitespace-only or non-string names return 400 and
    create nothing.
    """
    bad_bodies = [
        {},                      # name missing
        {"name": ""},            # empty
        {"name": "   "},         # whitespace-only
        {"name": 5},             # non-string
        {"name": None},          # non-string
        {"name": ["Alice"]},     # non-string
    ]
    for body in bad_bodies:
        r = srv.post("/api/members", json=body)
        assert r.status_code == 400, "body {!r} got {}".format(body, r.status_code)
        assert r.headers["content-type"].startswith("application/json")

    assert srv.get("/api/members").json() == []


def test_fr7_fr8_fr9_delete_semantics(srv):
    """Covers FR-7, FR-8, FR-9, EB-1, EB-9, FR-2.

    204 + no body while >=2 members remain; 409 on the last remaining
    member (who stays listed); 404 on an unknown id.
    """
    srv.add_member("Alice")
    srv.add_member("Bo")

    r = srv.delete("/api/members/2")
    assert r.status_code == 204
    assert r.content == b"", "204 must carry no body"
    assert srv.get("/api/members").json() == [{"id": 1, "name": "Alice"}]

    last = srv.delete("/api/members/1")
    assert last.status_code == 409
    assert last.headers["content-type"].startswith("application/json")
    assert srv.get("/api/members").json() == [{"id": 1, "name": "Alice"}]

    unknown = srv.delete("/api/members/999")
    assert unknown.status_code == 404
    assert unknown.headers["content-type"].startswith("application/json")
    assert srv.get("/api/members").json() == [{"id": 1, "name": "Alice"}]
