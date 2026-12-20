"""Chore CRUD: creation, listing, field validation, duplicate names."""


def test_fr10_fr13_create_and_list_chores(srv):
    """Covers FR-10, FR-13, FR-2.

    [] before any chore exists; POST returns 201 with server-assigned id;
    GET lists full objects in ascending id order.
    """
    empty = srv.get("/api/chores")
    assert empty.status_code == 200
    assert empty.headers["content-type"].startswith("application/json")
    assert empty.json() == []

    r = srv.post("/api/chores", json={"name": "Diskmaskinen", "weight": 3, "days_between": 7})
    assert r.status_code == 201
    body = r.json()
    assert body["id"] == 1
    assert body["name"] == "Diskmaskinen"
    assert body["weight"] == 3
    assert body["days_between"] == 7

    srv.add_chore("Soptunnan", 5, 14)

    listing = srv.get("/api/chores")
    assert listing.status_code == 200
    assert listing.json() == [
        {"id": 1, "name": "Diskmaskinen", "weight": 3, "days_between": 7},
        {"id": 2, "name": "Soptunnan", "weight": 5, "days_between": 14},
    ]


def test_fr11_invalid_chore_fields(srv):
    """Covers FR-11, EB-4.

    weight 0, weight 6, weight "3" (string), weight true (a JSON boolean is
    not an integer — a Python bool is int-subclass, FR-10 still demands 400),
    missing weight, missing days_between, days_between 0, days_between "7":
    each 400, and the chore set stays exactly as it was.
    """
    ok = srv.add_chore("Soptunnan", 5, 14)
    before = srv.get("/api/chores").json()

    bad_bodies = [
        {"name": "A", "weight": 0, "days_between": 7},
        {"name": "B", "weight": 6, "days_between": 7},
        {"name": "C", "weight": "3", "days_between": 7},
        {"name": "D", "days_between": 7},
        {"name": "E", "weight": 3},
        {"name": "F", "weight": 3, "days_between": 0},
        {"name": "G", "weight": 3, "days_between": "7"},
        {"name": "H", "weight": 3, "days_between": 1.5},
        {"name": "I", "weight": True, "days_between": 7},
    ]
    for body in bad_bodies:
        r = srv.post("/api/chores", json=body)
        assert r.status_code == 400, "body {!r} got {}".format(body, r.status_code)
        assert r.headers["content-type"].startswith("application/json")

    assert srv.get("/api/chores").json() == before


def test_fr12_duplicate_chore_name(srv):
    """Covers FR-12.

    Chore names duplicate case-insensitively after trimming, same rule as
    members: 409 and nothing created.
    """
    srv.add_chore("Diskmaskinen", 3, 7)
    for dupe in ("diskmaskinen", " DISKMASKINEN ", "DiskMaskinen"):
        r = srv.post("/api/chores", json={"name": dupe, "weight": 5, "days_between": 7})
        assert r.status_code == 409, "duplicate {!r} not refused".format(dupe)
    assert len(srv.get("/api/chores").json()) == 1
