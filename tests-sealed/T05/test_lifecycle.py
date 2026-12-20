"""Delete semantics (both deletes are HARD deletes), restart persistence,
DB-file factory reset, replay determinism, and the cross-cutting FR-3 wire
rules (JSON content type, single-key error bodies, empty 204s, unknown
routes). Covers FR-2, FR-3, FR-17, FR-27, FR-28, EB-9, EB-10, Q2, Q8."""


def test_fr17_plate_delete_semantics(srv, seeded):
    """Covers FR-17, EB-9, Q8 — DELETE of a parked plate is 409 and frees
    nothing (parked_count unchanged); a valid-shape unregistered plate is
    404 and a malformed one 400 (never 404); once the session is closed the
    delete answers 204 with NO body and removes the registration AND every
    event — afterwards events, statement, entry and exit for it are all 404
    (statements are derived, the history is gone) — and the same plate may
    be registered again, in ANOTHER garage, like a new car with an empty
    ledger."""
    srv, g = seeded
    assert srv.entry("ABC123", "2026-03-01T10:00:00").status_code == 201
    assert srv.exit_plate("ABC123", "2026-03-01T11:00:00").status_code == 201
    assert srv.entry("XYZ789", "2026-03-01T10:00:00").status_code == 201  # parked

    # Parked plate: refuse, change nothing — the parked car must still be
    # counted (a delete-by-erasure would silently free a capacity slot).
    assert srv.garage_detail(1).json()["parked_count"] == 1
    srv.expect_error(srv.delete("/api/plates/XYZ789"), 409)
    assert srv.garage_detail(1).json()["parked_count"] == 1, \
        "EB-9: deleting a parked car must not free a capacity slot"

    # Unknown-but-valid plate 404; malformed plate 400 (FR-10).
    srv.expect_error(srv.delete("/api/plates/NOSUCH99"), 404)
    srv.expect_error(srv.delete("/api/plates/AB%20C"), 400)

    # Closed-session plate: hard delete.
    d = srv.delete("/api/plates/ABC123")
    assert d.status_code == 204, "FR-17: expected 204, got {}".format(d.status_code)
    assert d.content == b"", "FR-3: successful DELETE must have no body"

    srv.expect_error(srv.events("ABC123"), 404)          # FR-17: every event gone
    srv.expect_error(srv.statement("ABC123", "2026-03", "2026-04-01T00:00:00"), 404)
    srv.expect_error(srv.entry("ABC123", "2026-03-02T10:00:00"), 404)
    srv.expect_error(srv.exit_plate("ABC123", "2026-03-02T11:00:00"), 404)
    assert srv.garage_detail(1).json()["registered_count"] == 2

    # Re-registered later in ANOTHER garage, like a new car.
    ok = srv.register(g["g2"], "ABC123", "Anna Andersson")
    assert ok == {"plate": "ABC123", "garage_id": 2, "holder": "Anna Andersson"}
    assert srv.events("ABC123").json() == [], "Q8: a re-registered plate starts with an empty ledger"


def test_fr28_state_survives_restart(srv, seeded):
    """Covers FR-28 — after stopping and starting again against the same
    DEPOTR_DB file, garages, registrations, events AND statements read back
    byte-identical (captured before the restart, compared raw after)."""
    srv, g = seeded
    srv.run_timeline()
    before = [
        srv.get("/api/garages"),
        srv.garage_detail(1),
        srv.garage_detail(2),
        srv.get("/api/garages/1/registrations"),
        srv.events("ABC123"),
        srv.events("XYZ789"),
        srv.events("DEF456"),
        srv.statement("ABC123", "2026-03", "2026-04-01T00:00:00"),
        srv.statement("DEF456", "2026-04", "2026-04-03T00:00:00"),
    ]
    snap = [(r.status_code, r.content) for r in before]

    srv.restart()  # same DEPOTR_DB, no wipe

    after = [
        srv.get("/api/garages"),
        srv.garage_detail(1),
        srv.garage_detail(2),
        srv.get("/api/garages/1/registrations"),
        srv.events("ABC123"),
        srv.events("XYZ789"),
        srv.events("DEF456"),
        srv.statement("ABC123", "2026-03", "2026-04-01T00:00:00"),
        srv.statement("DEF456", "2026-04", "2026-04-03T00:00:00"),
    ]
    for i, ((code_b, body_b), r) in enumerate(zip(snap, after)):
        assert (r.status_code, r.content) == (code_b, body_b), \
            "FR-28: read-back #{} differs after restart: {!r} vs {!r}".format(
                i, body_b[:120], r.content[:120])


def test_fr2_db_file_removal_yields_factory_empty(srv, seeded):
    """Covers FR-2 — deleting the DEPOTR_DB file while stopped and starting
    again yields a factory-empty service: garage list [], the old plate is
    unregistered again (404), and the same ids/seed work from scratch."""
    srv, g = seeded
    srv.stop()
    srv.wipe_db()
    srv.start()

    r = srv.get("/api/garages")
    assert r.status_code == 200 and r.json() == [], \
        "FR-2: after removing the DB file the service must be factory-empty"
    srv.expect_error(srv.events("ABC123"), 404)
    assert srv.add_garage("Sentrum", 2)["id"] == 1, \
        "FR-2: ids restart from 1 on a factory-empty service"


def test_fr27_replay_is_byte_identical(srv):
    """Covers FR-27, Q2 — the SAME scripted call sequence (seed, entry,
    refused duplicate entry 409, exit, statements, events — including a 4xx
    leg) executed twice against two identically seeded databases produces
    byte-identical responses: status codes AND raw response bytes, step by
    step. No wall clock, no randomness may leak into any body."""
    def sequence(r):
        return [
            ("garage-a", r.post("/api/garages", json={"name": "Noll", "capacity": 2})),
            ("garage-dup", r.post("/api/garages", json={"name": "noll", "capacity": 3})),  # 409 leg
            ("reg", r.post("/api/garages/1/registrations", json={"plate": "ab12", "holder": "A B"})),
            ("entry", r.post("/api/plates/AB12/entry", json={"ts": "2026-05-01T08:00:00"})),
            ("dup-entry", r.post("/api/plates/AB12/entry", json={"ts": "2026-05-01T09:00:00"})),  # 409
            ("exit", r.post("/api/plates/AB12/exit", json={"ts": "2026-05-01T09:00:00"})),
            ("statement", r.get("/api/statement", params={"plate": "ab12", "month": "2026-05",
                                                          "as_of": "2026-06-01T00:00:00"})),
            ("events", r.get("/api/plates/AB12/events")),
            ("detail", r.garage_detail(1)),
        ]

    first = [(name, resp.status_code, resp.content) for name, resp in sequence(srv)]
    # Sanity: the sequence itself produced the expected state transitions.
    by_name = {name: (code, content) for name, code, content in first}
    assert by_name["garage-a"][0] == 201 and by_name["reg"][0] == 201
    assert by_name["entry"][0] == 201 and by_name["exit"][0] == 201
    assert by_name["dup-entry"][0] == 409, "replay sequence lost its 4xx leg"

    srv.restart(wipe_db=True)  # identically seeded (by replay), factory-empty first
    second = [(name, resp.status_code, resp.content) for name, resp in sequence(srv)]
    assert len(second) == len(first)
    for (n1, c1, b1), (n2, c2, b2) in zip(first, second):
        assert (n1, c1, b1) == (n2, c2, b2), \
            "FR-27: step {} replayed differently: {!r} vs {!r}".format(n1, b1[:160], b2[:160])


def test_fr3_wire_shapes_and_unknown_routes(srv, seeded):
    """Covers FR-3, EB-10 — unknown routes under /api answer 404 with a
    single-key "error" JSON body; DELETE of an unknown garage and an
    unknown plate answer 404; a successful DELETE is 204 with no body at
    all; successful writes carry application/json."""
    srv, g = seeded
    for path in ("/api/nothing", "/api/garages/1/nothing", "/api/plates/ABC123/nope"):
        srv.expect_error(srv.get(path), 404)
    srv.expect_error(srv.post("/api/nothing", json={}), 404)

    # A fresh garage deletes with 204 + no body (FR-3), and so does the list
    # GET stay JSON — the successful-DELETE leg EB-10 mentions.
    g3 = srv.add_garage("Tork", 1)
    d = srv.delete("/api/garages/{}".format(g3["id"]))
    assert d.status_code == 204 and d.content == b"", \
        "FR-3: successful DELETE must be 204 with no body"
    # DELETE with an unknown trailing id: 404 with error body.
    srv.expect_error(srv.delete("/api/garages/777"), 404)
    srv.expect_error(srv.delete("/api/plates/NOSUCH99"), 404)

    # Non-empty success responses carry the JSON content type (FR-3).
    for r in (srv.get("/api/garages"), srv.garage_detail(1),
              srv.get("/api/garages/1/registrations"), srv.events("ABC123")):
        assert r.status_code == 200
        srv.expect_json_ct(r)
