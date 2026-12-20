"""T08 article delete: FR-10, FR-11, FR-12, FR-21 immutability, EB-10, Q3."""

from conftest import snapshot


def test_delete_with_stock_409_removes_nothing(worked):
    """Worked S6 / FR-11 / EB-10: stock 25 > 0 → 409, state byte-identical."""
    srv = worked
    before = snapshot(srv)
    r = srv.delete("/api/articles/1")
    assert r.status_code == 409
    assert isinstance(r.json(), dict) and "error" in r.json()
    assert snapshot(srv) == before, "a refused delete must remove nothing"
    assert srv.delete("/api/articles/2").status_code == 409, "art 2 still holds 20 pieces → 409 too"


def test_delete_zero_stock_204_and_reads_404_after(srv):
    """FR-10: total remaining exactly 0 → 204; afterwards GET article + GET lager → 404."""
    srv.add_article("Kanelbulle", 5)
    srv.add_batch(1, 4, "3.50", "2026-01-05")
    srv.add_article("HeltTom", 0)  # never had a batch: total remaining 0 as well
    srv.ship(1, 4)                 # drains batch 1 to exactly 0 remaining
    d1 = srv.delete("/api/articles/1")
    assert d1.status_code == 204
    assert d1.content == b"", "204 carries no body"
    assert srv.get("/api/articles/1").status_code == 404, "deleted article must read 404"
    assert srv.get("/api/articles/1/lager").status_code == 404, "its lager must read 404"
    d2 = srv.delete("/api/articles/2")
    assert d2.status_code == 204, "zero-batch article has 0 remaining → deletable"
    assert srv.get("/api/articles").json() == [], "both articles gone from the list"


def test_delete_keeps_shipment_history_immutable(srv):
    """FR-21 / Q3 / EB-10: after a 204 cascade, GET /api/shipments stays byte-identical."""
    srv.add_article("Kanelbulle", 0)
    srv.add_batch(1, 10, "3.50", "2026-01-05")
    srv.add_batch(1, 6, "4.00", "2026-02-01")
    srv.ship(1, 12)  # splits b1 (10) + b2 (2); namn copied at shipment time
    srv.ship(1, 4)   # drains the rest → total remaining exactly 0
    ships_before = srv.get("/api/shipments")
    assert srv.delete("/api/articles/1").status_code == 204
    ships_after = srv.get("/api/shipments")
    assert ships_after.content == ships_before.content, (
        "shipment rows are an immutable snapshot; the cascade must not rewrite them")
    row = ships_after.json()[0]
    assert row["namn"] == "Kanelbulle", "copied namn survives the delete"
    assert row["lines"] == [
        {"batch_id": 1, "datum": "2026-01-05", "antal": 10, "enhetspris_kr": "3.50", "kostnad_kr": "35.00"},
        {"batch_id": 2, "datum": "2026-02-01", "antal": 2, "enhetspris_kr": "4.00", "kostnad_kr": "8.00"},
    ], "line snapshots (batch id, date, unit price, cost) survive the batch rows vanishing"
    assert row["cogs_kr"] == "43.00"


def test_delete_unknown_or_bad_id_404(srv):
    """FR-12: 404 for a nonexistent id, incl. ≤ 0 and non-integer path ids."""
    srv.add_article("Kanelbulle", 0)
    for path in ("/api/articles/999", "/api/articles/0", "/api/articles/-3", "/api/articles/abc"):
        r = srv.delete(path)
        assert r.status_code == 404, "DELETE {} must be 404, got {}".format(path, r.status_code)
        assert isinstance(r.json(), dict) and "error" in r.json()
