"""Garage CRUD: list/create shapes, validation, duplicate names, detail counts,
delete legs. Covers FR-3..FR-9, EB-10 (garage side)."""


def test_fr4_empty_garage_list_on_fresh_service(srv):
    """Covers FR-4, FR-3 — a factory-fresh service lists zero garages.

    GET /api/garages answers 200 with [] (FR-4: "[] before any garage
    exists") and FR-1/FR-2 (fresh DEPOTR_DB file = factory-empty); the
    non-empty-body JSON rule of FR-3 is proven on the 201 leg below, since
    [] is a valid JSON body but the header must still say application/json.
    """
    r = srv.get("/api/garages")
    assert r.status_code == 200
    srv.expect_json_ct(r)
    assert r.json() == [], "FR-4: list must be [] on a factory-empty service"


def test_fr5_create_shapes_ids_and_list_order(srv):
    """Covers FR-5, FR-4 — creates return 201 with the pinned garage shape
    and ids 1,2,3 in creation order; GET lists every garage in ascending id
    order. Swedish "Väst" round-trips verbatim (names are free text; only
    PLATES are ASCII-pinned per Q3)."""
    a = srv.post("/api/garages", json={"name": "Norra", "capacity": 1})
    assert a.status_code == 201
    srv.expect_json_ct(a)
    assert a.json() == {"id": 1, "name": "Norra", "capacity": 1}, \
        "FR-5: create body must be exactly {id,name,capacity}, got {!r}".format(a.json())
    b = srv.post("/api/garages", json={"name": "Väst", "capacity": 7})
    assert b.status_code == 201
    assert b.json() == {"id": 2, "name": "Väst", "capacity": 7}
    c = srv.post("/api/garages", json={"name": "Södra", "capacity": 10})
    assert c.status_code == 201
    assert c.json() == {"id": 3, "name": "Södra", "capacity": 10}

    lst = srv.get("/api/garages")
    assert lst.status_code == 200
    assert lst.json() == [
        {"id": 1, "name": "Norra", "capacity": 1},
        {"id": 2, "name": "Väst", "capacity": 7},
        {"id": 3, "name": "Södra", "capacity": 10},
    ], "FR-4: ascending-id list order violated"


def test_fr6_invalid_garage_creates_all_400(srv):
    """Covers FR-6, FR-3 — every malformed create is 400 with a single-key
    error body and creates NOTHING (list stays []): name missing, empty,
    whitespace-only, non-string; capacity missing, 0, below 1, a string,
    1.5, and JSON booleans (FR-6: true/false do not count as integers)."""
    bad = [
        {"capacity": 2},                       # name missing
        {"name": "", "capacity": 2},           # name empty
        {"name": "   ", "capacity": 2},        # name whitespace-only
        {"name": 5, "capacity": 2},            # name not a string
        {"name": None, "capacity": 2},         # name not a string
        {"name": "OK"},                        # capacity missing
        {"name": "OK", "capacity": 0},         # capacity below 1
        {"name": "OK", "capacity": -3},        # capacity below 1
        {"name": "OK", "capacity": "2"},       # capacity not an integer
        {"name": "OK", "capacity": 1.5},       # capacity not an integer
        {"name": "OK", "capacity": True},      # FR-6: JSON true is not an integer
        {"name": "OK", "capacity": False},     # FR-6: JSON false is not an integer
    ]
    for payload in bad:
        srv.expect_error(srv.post("/api/garages", json=payload), 400)
    assert srv.get("/api/garages").json() == [], \
        "FR-6: a 400 create must create nothing — list must still be []"


def test_fr7_duplicate_name_409_case_insensitive_first_spelling_wins(srv):
    """Covers FR-7 — a name equal (case-insensitively, after trimming
    surrounding whitespace) to an existing garage is a 409 that creates
    nothing, and the stored name keeps the FIRST spelling."""
    assert srv.post("/api/garages", json={"name": "Sentrum", "capacity": 2}).status_code == 201
    for dup in ("SENTRUM", "sentrum", "  sentrum  ", "Sentrum"):
        srv.expect_error(srv.post("/api/garages", json={"name": dup, "capacity": 3}), 409)
    lst = srv.get("/api/garages").json()
    assert len(lst) == 1, "FR-7: a 409 duplicate must create nothing, list is {!r}".format(lst)
    assert lst[0]["name"] == "Sentrum", "FR-7: first spelling must win, got {!r}".format(lst[0])


def test_fr8_garage_detail_counts_and_404(srv):
    """Covers FR-8 — detail carries registered_count and parked_count, which
    track registrations and OPEN sessions (a second car parked raises it, the
    exit lowers it), and an unknown id is 404 with an error body."""
    assert srv.post("/api/garages", json={"name": "G", "capacity": 2}).status_code == 201
    srv.register(1, "AAA1", "Anna")
    srv.register(1, "BBB2", "Bo")

    r = srv.garage_detail(1)
    assert r.status_code == 200
    assert r.json() == {"id": 1, "name": "G", "capacity": 2,
                        "registered_count": 2, "parked_count": 0}, \
        "FR-8: detail shape wrong: {!r}".format(r.json())

    assert srv.entry("AAA1", "2026-03-01T10:00:00").status_code == 201
    assert srv.entry("BBB2", "2026-03-01T10:05:00").status_code == 201
    assert srv.garage_detail(1).json() == {"id": 1, "name": "G", "capacity": 2,
                                          "registered_count": 2, "parked_count": 2}, \
        "FR-8: parked_count must count open sessions"

    assert srv.exit_plate("AAA1", "2026-03-01T11:00:00").status_code == 201
    assert srv.garage_detail(1).json()["parked_count"] == 1, \
        "FR-8: parked_count must drop when a session closes"

    srv.expect_error(srv.garage_detail(4242), 404)


def test_fr9_delete_garage_legs(srv, seeded):
    """Covers FR-9, EB-10 — 409 + unchanged garage while registrations
    exist; 204 (no body) on a garage with none; gone from the list and 404
    afterwards; unknown id is 404."""
    srv, g = seeded
    srv.expect_error(srv.delete("/api/garages/1"), 409)  # 3 registrations on g1
    assert srv.garage_detail(1).json()["registered_count"] == 3, \
        "FR-9: a 409 delete must change nothing"

    g3 = srv.add_garage("Tom", 1)  # no registrations
    d = srv.delete("/api/garages/{}".format(g3["id"]))
    assert d.status_code == 204, "FR-9: expected 204, got {}".format(d.status_code)
    assert d.content == b"", "FR-3: successful DELETE must have no body"
    assert [x["id"] for x in srv.get("/api/garages").json()] == [1, 2], \
        "FR-9: deleted garage must vanish from the list"
    srv.expect_error(srv.garage_detail(g3["id"]), 404)
    srv.expect_error(srv.delete("/api/garages/{}".format(g3["id"])), 404)
    srv.expect_error(srv.delete("/api/garages/999"), 404)  # EB-10 unknown id


def test_fr10_holder_validation_legs(srv):
    """Covers FR-10 (holder half), FR-6-analogue — holder must be a string,
    non-empty after trimming, and is STORED trimmed; each failure is a 400
    that registers nothing."""
    assert srv.post("/api/garages", json={"name": "G", "capacity": 2}).status_code == 201

    bad = [
        {"plate": "AAA1"},                       # holder missing
        {"plate": "AAA1", "holder": ""},         # empty
        {"plate": "AAA1", "holder": "  \t "},    # whitespace-only
        {"plate": "AAA1", "holder": 42},         # not a string
        {"plate": "AAA1", "holder": None},       # not a string
    ]
    for payload in bad:
        srv.expect_error(srv.post("/api/garages/1/registrations", json=payload), 400)
    assert srv.get("/api/garages/1/registrations").json() == [], \
        "FR-10: rejected holders must register nothing"

    ok = srv.post("/api/garages/1/registrations", json={"plate": "AAA1", "holder": "  Anna  "})
    assert ok.status_code == 201
    assert ok.json() == {"plate": "AAA1", "garage_id": 1, "holder": "Anna"}, \
        "FR-10: holder must be stored trimmed, got {!r}".format(ok.json())


def test_fr11_plate_path_normalization_legs(srv, seeded):
    """Covers FR-10, EB-4 — a VALID plate works through the URL path, so
    lowercase input at registration must have been stored and be addressable
    in its normalized uppercase form (spec seed uses lowercase "xyz789");
    a malformed plate in a path is 400 — NOT 404 — even for a plate nobody
    registered (FR-10: malformed is 400 everywhere it is supplied)."""
    srv, g = seeded
    r = srv.entry("XYZ789", "2026-03-01T10:00:00")
    assert r.status_code == 201
    assert r.json() == {"plate": "XYZ789", "garage_id": 1, "kind": "entry",
                        "ts": "2026-03-01T10:00:00"}, \
        "FR-10/FR-14: lowercase seed input must be addressable uppercase-normalized"
    # Lowercase IN THE PATH is also normalized (FR-10 applies to path segments).
    e = srv.exit_plate("xyz789", "2026-03-01T10:30:00")
    assert e.status_code == 201 and e.json()["plate"] == "XYZ789", \
        "FR-10: path plate must normalize: {!r}".format(e.json())

    # Malformed plates in a path resolve to 400, both unknown-but-malformed.
    srv.expect_error(srv.get("/api/plates/AB%20C/events"), 400)   # internal space (EB-4)
    srv.expect_error(srv.get("/api/plates/A/events"), 400)        # length 1 < 2
    srv.expect_error(srv.post("/api/plates/A/entry", json={"ts": "2026-03-01T10:00:00"}), 400)
    # A well-formed but unregistered plate is 404 (contrast leg).
    srv.expect_error(srv.get("/api/plates/NOSUCH99/events"), 404)
