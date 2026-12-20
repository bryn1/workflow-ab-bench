"""Registration endpoints: create shape, system-wide plate uniqueness,
garage 404, plate alphabet (ASCII-pinned), sorted listing. Covers
FR-10..FR-12, EB-4."""


def test_fr11_register_ok_lowercase_stored_uppercase(srv):
    """Covers FR-11, FR-10, EB-4 (lowercase leg) — POST registrations with a
    LOWERCASE plate is legal (frozen Q3: "lowercase input is legal and stored
    uppercased") and returns 201 with exactly {"plate","garage_id","holder"}
    carrying the normalized uppercase plate. (The brief floated a "400 on
    lowercase" leg; SPEC WINS — Q3/EB-4 pin lowercase as accepted.)"""
    assert srv.post("/api/garages", json={"name": "G", "capacity": 2}).status_code == 201
    r = srv.post("/api/garages/1/registrations", json={"plate": "abc123", "holder": "Anna Andersson"})
    assert r.status_code == 201
    srv.expect_json_ct(r)
    assert r.json() == {"plate": "ABC123", "garage_id": 1, "holder": "Anna Andersson"}, \
        "FR-10/FR-11: stored plate must be the normalized uppercase form, got {!r}".format(r.json())

    # Normalized form is what later calls must use and what the list shows.
    assert srv.entry("ABC123", "2026-03-01T10:00:00").status_code == 201
    lst = srv.get("/api/garages/1/registrations").json()
    assert lst == [{"plate": "ABC123", "holder": "Anna Andersson"}]


def test_fr11_plate_unique_system_wide(srv, seeded):
    """Covers FR-11 — a plate already registered anywhere in the system is
    409 in ANY garage (plates are system-unique, one garage per plate) and
    registers nothing in the second garage; and registration against an
    unknown garage id is 404, leaving the plate unregistered (entry 404)."""
    srv, g = seeded
    dup = srv.post("/api/garages/{}/registrations".format(g["g2"]),
                   json={"plate": "ABC123", "holder": "Anna Again"})
    srv.expect_error(dup, 409)
    dup_norm = srv.post("/api/garages/{}/registrations".format(g["g2"]),
                        json={"plate": "abc123", "holder": "Anna Again"})  # normalized form too
    srv.expect_error(dup_norm, 409)
    assert srv.get("/api/garages/2/registrations").json() == [], \
        "FR-11: a 409 duplicate must register nothing in the other garage"
    assert srv.garage_detail(2).json()["registered_count"] == 0

    unknown = srv.post("/api/garages/4242/registrations", json={"plate": "ZZZ1", "holder": "Zed"})
    srv.expect_error(unknown, 404)                                        # unknown garage
    srv.expect_error(srv.get("/api/garages/4242/registrations"), 404)     # FR-12 leg
    srv.expect_error(srv.entry("ZZZ1", "2026-03-01T10:00:00"), 404)       # nothing got registered


def test_fr10_plate_alphabet_legs(srv):
    """Covers FR-10, EB-4 — the plate alphabet is ASCII-pinned
    ^[A-Z0-9]{2,10}$ after trim+ASCII-uppercase: "ÖPN123" (Swedish ö is NOT
    in the plate alphabet, Q3), "ABC-123", "ABC 123", "A" (too short), "" and
    a non-string each return 400 and register nothing. Counter-legs: valid
    ASCII-free-of-unicode plates register — a 2-char plate and a 10-char
    plate (both boundaries), and surrounding whitespace is trimmed into the
    normalized form."""
    assert srv.post("/api/garages", json={"name": "G", "capacity": 3}).status_code == 201
    bad = [
        "ÖPN123",        # EB-4/Q3: non-ASCII letter (the unicode 400-leg)
        "ABC-123",       # EB-4: hyphen
        "ABC 123",       # EB-4: internal space
        "A",             # EB-4: below the 2-char floor
        "ABC.123",       # Q3: dots rejected
        "",              # EB-4: empty
        "ABCDEFGHIJKL",  # above the 10-char ceiling
    ]
    for plate in bad:
        srv.expect_error(srv.post("/api/garages/1/registrations",
                                  json={"plate": plate, "holder": "Anna"}), 400)
    srv.expect_error(srv.post("/api/garages/1/registrations",
                              json={"plate": 12345, "holder": "Anna"}), 400)  # non-string
    assert srv.get("/api/garages/1/registrations").json() == [], \
        "EB-4: every malformed plate must register nothing"

    # Valid-boundary legs (200-side of the regex bounds).
    assert srv.register(1, "AB", "Anna") == {"plate": "AB", "garage_id": 1, "holder": "Anna"}
    assert srv.register(1, "ABCDEFGHIJ", "Bo") == {"plate": "ABCDEFGHIJ", "garage_id": 1, "holder": "Bo"}
    ok = srv.post("/api/garages/1/registrations", json={"plate": "  q9  ", "holder": "Eva"})
    assert ok.status_code == 201 and ok.json()["plate"] == "Q9", \
        "FR-10: surrounding whitespace is trimmed before the match, got {!r}".format(ok.json())


def test_fr12_registration_list_sorted_and_empty(srv, seeded):
    """Covers FR-12 — the garage registration list is [{"plate","holder"}] in
    ascending plate ASCII order (seed: ABC123, DEF456, XYZ789 — insertion
    order ABC,XYZ,DEF must NOT leak), [] for a garage with none, and 404 for
    an unknown garage."""
    srv, g = seeded
    r = srv.get("/api/garages/1/registrations")
    assert r.status_code == 200
    srv.expect_json_ct(r)
    assert r.json() == [
        {"plate": "ABC123", "holder": "Anna Andersson"},
        {"plate": "DEF456", "holder": "Eva Eriksson"},
        {"plate": "XYZ789", "holder": "Bo Bengtsson"},
    ], "FR-12: ascending plate order with exactly {plate,holder} items violated"

    empty = srv.get("/api/garages/2/registrations")
    assert empty.status_code == 200 and empty.json() == [], "FR-12: empty garage must answer []"
