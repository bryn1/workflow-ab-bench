"""T08 shipments & FIFO: FR-19..FR-24, FR-20/FR-21 order key and öre math,
FR-22 shortage atomicity, EB-1, EB-2, EB-4, worked example S1-S4.

Every money claim here is an EXACT string comparison against the spec's
hand-verified öre table — never floats, never round().
"""


def test_eb1_same_datum_tie_insertion_order(srv):
    """EB-1 / Q1: two batches share a datum — the one created first is consumed first.

    Distinct prices make an order flip observable in the money: consuming b2
    first would yield "10.00" where the contract pins "5.00".
    """
    srv.add_article("Kanelbulle", 0)
    srv.add_batch(1, 10, "1.00", "2026-01-05")  # batch 1
    srv.add_batch(1, 10, "2.00", "2026-01-05")  # batch 2, same datum
    ship = srv.ship(1, 5)
    assert ship["lines"] == [
        {"batch_id": 1, "datum": "2026-01-05", "antal": 5, "enhetspris_kr": "1.00", "kostnad_kr": "5.00"},
    ], "same-datum tie must follow ascending batch_id"
    assert ship["cogs_kr"] == "5.00"
    assert ship["namn"] == "Kanelbulle"


def test_s1_worked_example_exact(srv):
    """Worked example S1: art 1, 130 pcs → 100×b1 + 30×b2, cogs exactly "470.00"."""
    # Re-seed inline (same as `seeded` fixture) to keep this test self-describing.
    srv.add_article("Kanelbulle", 30)
    srv.add_article("Kardemummabulle", 10)
    srv.add_batch(1, 100, "3.50", "2026-01-05")
    srv.add_batch(1, 50, "4.00", "2026-01-05")
    srv.add_batch(1, 40, "4.25", "2026-01-12")
    r = srv.import_csv()
    assert r.status_code == 200 and r.json()["imported"] == 3
    ship = srv.ship(1, 130)
    assert ship["id"] == 1
    assert ship["article_id"] == 1
    assert ship["namn"] == "Kanelbulle"
    assert ship["antal"] == 130
    assert ship["lines"] == [
        {"batch_id": 1, "datum": "2026-01-05", "antal": 100, "enhetspris_kr": "3.50", "kostnad_kr": "350.00"},
        {"batch_id": 2, "datum": "2026-01-05", "antal": 30, "enhetspris_kr": "4.00", "kostnad_kr": "120.00"},
    ]
    assert ship["cogs_kr"] == "470.00", "35000 + 12000 öre = 47000 öre = exactly '470.00'"


def test_s2_split_across_datums_exact_ore(srv):
    """Worked example S2 after S1: 20×b2@400 + 25×b3@425 → "186.25" (8000+10625 öre)."""
    srv.add_article("Kanelbulle", 30)
    srv.add_article("Kardemummabulle", 10)
    srv.add_batch(1, 100, "3.50", "2026-01-05")
    srv.add_batch(1, 50, "4.00", "2026-01-05")
    srv.add_batch(1, 40, "4.25", "2026-01-12")
    r = srv.import_csv()
    assert r.status_code == 200 and r.json()["imported"] == 3
    srv.ship(1, 130)  # S1
    ship = srv.ship(1, 45)  # S2
    assert ship["id"] == 2
    assert ship["lines"] == [
        {"batch_id": 2, "datum": "2026-01-05", "antal": 20, "enhetspris_kr": "4.00", "kostnad_kr": "80.00"},
        {"batch_id": 3, "datum": "2026-01-12", "antal": 25, "enhetspris_kr": "4.25", "kostnad_kr": "106.25"},
    ]
    assert ship["cogs_kr"] == "186.25", "8000 + 10625 öre = 18625 öre = exactly '186.25'"


def test_s3_and_drain_order_key(worked):
    """Worked S3 (art 2, 25×b4 + 5×b6 → "180.00") + draining art 1.

    The drain leg pins the ORDER KEY across the import boundary: b5 was created
    AFTER b3 (higher id) but has a LATER datum, so b3 (2026-01-12) must be
    consumed before b5 (2026-01-20): 15×425 + 10×375 = 6375+3750 = 10125 öre.
    """
    srv = worked
    ships = srv.get("/api/shipments").json()
    assert [s["id"] for s in ships] == [1, 2, 3]
    s3 = ships[2]  # S3 already shipped by the fixture
    assert s3["lines"] == [
        {"batch_id": 4, "datum": "2026-02-01", "antal": 25, "enhetspris_kr": "6.00", "kostnad_kr": "150.00"},
        {"batch_id": 6, "datum": "2026-02-03", "antal": 5, "enhetspris_kr": "6.00", "kostnad_kr": "30.00"},
    ]
    assert s3["cogs_kr"] == "180.00"
    drain = srv.ship(1, 25)  # exactly the art-1 remaining total
    assert drain["lines"] == [
        {"batch_id": 3, "datum": "2026-01-12", "antal": 15, "enhetspris_kr": "4.25", "kostnad_kr": "63.75"},
        {"batch_id": 5, "datum": "2026-01-20", "antal": 10, "enhetspris_kr": "3.75", "kostnad_kr": "37.50"},
    ], "FIFO order key is (datum, batch_id): b3 before b5 despite b5's later id"
    assert drain["cogs_kr"] == "101.25"
    assert srv.get("/api/articles/1/lager").json() == [], "a batch at remaining 0 is fully drained"


def test_s4_shortage_409_zero_side_effects(worked):
    """FR-22 / EB-2 / Q7: 30 > 25 remaining → 409 with the exact message, ZERO side effects."""
    srv = worked
    from conftest import snapshot
    before = snapshot(srv)
    r = srv.post("/api/shipments", json={"article_id": 1, "antal": 30})
    assert r.status_code == 409
    assert r.json() == {"error": "Otillräckligt lager"}, "shortage body is pinned verbatim, got {!r}".format(r.text)
    after = snapshot(srv)
    assert after == before, "a refused shipment must leave zero trace (lager, shipments, larm byte-identical)"
    # ...and the full stock is still shippable — nothing was partially consumed.
    drain = srv.ship(1, 25)
    assert drain["id"] == 4, "no shipment id may be burned by the refused attempt"
    # An emptied article now short-ships against 0 too: 1 > 0 → 409, not 404/400.
    assert srv.post("/api/shipments", json={"article_id": 1, "antal": 1}).status_code == 409


def test_shipment_validation_and_precedence(worked):
    """FR-23 / EB-4: bad antal → 400 nothing; ghost article → 404; 400 outranks 404."""
    srv = worked
    before_ships = srv.get("/api/shipments").content
    for bad in (0, -1, 1.5, True, False, None, "5"):
        r = srv.post("/api/shipments", json={"article_id": 1, "antal": bad})
        assert r.status_code == 400, "antal {!r} must be 400, got {}".format(bad, r.status_code)
    assert srv.post("/api/shipments", json={"article_id": 1}).status_code == 400
    ghost = srv.post("/api/shipments", json={"article_id": 999, "antal": 1})
    assert ghost.status_code == 404, "valid body naming a nonexistent article → 404"
    both = srv.post("/api/shipments", json={"article_id": 999, "antal": 0})
    assert both.status_code == 400, "400 takes precedence over 404 (FR-23)"
    assert srv.get("/api/shipments").content == before_ships, "400/404 create no shipment rows"


def test_get_shipments_order_and_growth(srv):
    """FR-24 + FR-19 list shape: ascending id; each object full shipment object."""
    assert srv.get("/api/shipments").json() == []
    srv.add_article("Kanelbulle", 0)
    srv.add_batch(1, 10, "2.50", "2026-01-05")
    s1 = srv.ship(1, 4)
    s2 = srv.ship(1, 6)
    lst = srv.get("/api/shipments")
    assert lst.status_code == 200
    got = lst.json()
    assert [s["id"] for s in got] == [1, 2], "shipments in ascending id order"
    assert got == [s1, s2], "listed shipment objects equal the ones returned at creation"
    assert got[0]["lines"][0]["kostnad_kr"] == "10.00" and got[0]["cogs_kr"] == "10.00"
