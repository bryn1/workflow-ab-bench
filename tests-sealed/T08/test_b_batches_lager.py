"""T08 batches + remaining-stock listing: FR-13..FR-18, EB-4, EB-5, EB-6.

Money is asserted as EXACT strings throughout (FR-15: ^[0-9]+\\.[0-9]{2}$).
"""

import re

MONEY_RE = re.compile(r"^[0-9]+\.[0-9]{2}$")


def test_batch_create_echo(srv):
    """FR-13: 201 echoes {id, article_id, antal, enhetspris_kr, datum}; antal as given."""
    srv.add_article("Kanelbulle", 0)
    r = srv.post("/api/batches", json={
        "article_id": 1, "antal": 100, "enhetspris_kr": "3.50", "datum": "2026-01-05"})
    assert r.status_code == 201
    assert r.json() == {"id": 1, "article_id": 1, "antal": 100, "enhetspris_kr": "3.50", "datum": "2026-01-05"}


def test_lager_sort_remaining_empty_and_404(srv):
    """FR-18: remaining>0 only, REMAINING qty, sorted (datum asc, batch_id asc); [] and 404."""
    srv.add_article("Kanelbulle", 0)
    srv.add_batch(1, 5, "9.99", "2026-03-01")   # batch 1 — latest datum, lowest id
    srv.add_batch(1, 7, "1.00", "2026-01-01")   # batch 2 — earliest datum
    srv.add_batch(1, 3, "2.00", "2026-01-01")   # batch 3 — shares datum with 2, higher id
    r = srv.get("/api/articles/1/lager")
    assert r.status_code == 200
    assert r.json() == [
        {"batch_id": 2, "datum": "2026-01-01", "antal": 7, "enhetspris_kr": "1.00"},
        {"batch_id": 3, "datum": "2026-01-01", "antal": 3, "enhetspris_kr": "2.00"},
        {"batch_id": 1, "datum": "2026-03-01", "antal": 5, "enhetspris_kr": "9.99"},
    ], "lager must sort by datum first, then batch_id"
    srv.ship(1, 8)  # drains batch 2 fully, takes 1 from batch 3
    after = srv.get("/api/articles/1/lager").json()
    assert after == [
        {"batch_id": 3, "datum": "2026-01-01", "antal": 2, "enhetspris_kr": "2.00"},
        {"batch_id": 1, "datum": "2026-03-01", "antal": 5, "enhetspris_kr": "9.99"},
    ], "emptied batch must leave the list; survivors show REMAINING qty"
    srv.ship(1, 7)  # empties the article
    assert srv.get("/api/articles/1/lager").json() == [], "[] for an existing article with no remaining stock"
    miss = srv.get("/api/articles/999/lager")
    assert miss.status_code == 404


def test_batch_antal_validation(srv):
    """FR-14 / EB-4: inbound antal 0, negative, fractional, bool, missing → 400, no batch."""
    srv.add_article("Kanelbulle", 0)
    for bad in (0, -5, 1.5, True, False, None, "5"):
        body = {"article_id": 1, "antal": bad, "enhetspris_kr": "1.00", "datum": "2026-01-05"}
        r = srv.post("/api/batches", json=body)
        assert r.status_code == 400, "antal {!r} must be 400, got {}".format(bad, r.status_code)
    body = {"article_id": 1, "enhetspris_kr": "1.00", "datum": "2026-01-05"}
    assert srv.post("/api/batches", json=body).status_code == 400, "missing antal must be 400"
    assert srv.get("/api/articles/1/lager").json() == [], "no 400 may create a batch row"


def test_batch_money_format(srv):
    """FR-15 / EB-5: money is a string "^[0-9]+\\.[0-9]{2}$"; each bad form 400s; "0.00" legal."""
    srv.add_article("Kanelbulle", 0)
    bad_prices = ["4.0", "4.000", "4,00", "-1.00", "", "0", ".50", "1.2", "+1.00", "1.", "abc", "0.5"]
    for bad in bad_prices:
        r = srv.post("/api/batches", json={"article_id": 1, "antal": 5, "enhetspris_kr": bad, "datum": "2026-01-05"})
        assert r.status_code == 400, "price {!r} must be 400, got {}".format(bad, r.status_code)
    r = srv.post("/api/batches", json={"article_id": 1, "antal": 5, "enhetspris_kr": 4.0, "datum": "2026-01-05"})
    assert r.status_code == 400, "a JSON number price (4.0) must be 400 — money is a string"
    r = srv.post("/api/batches", json={"article_id": 1, "antal": 5, "datum": "2026-01-05"})
    assert r.status_code == 400, "missing price must be 400"
    assert srv.get("/api/articles/1/lager").json() == [], "no rejected price may create a batch"
    ok = srv.post("/api/batches", json={"article_id": 1, "antal": 5, "enhetspris_kr": "0.00", "datum": "2026-01-05"})
    assert ok.status_code == 201, '"0.00" is legal (free goods)'
    assert ok.json()["enhetspris_kr"] == "0.00"
    ship = srv.ship(1, 5)  # free goods → exact zero money strings, never 0 or "0"
    assert ship["cogs_kr"] == "0.00"
    assert ship["lines"][0]["kostnad_kr"] == "0.00"
    assert isinstance(ship["cogs_kr"], str) and MONEY_RE.match(ship["cogs_kr"])


def test_batch_date_validation(srv):
    """FR-16 / EB-6: real calendar dates only; future dates legal; shapes and phantoms 400."""
    srv.add_article("Kanelbulle", 0)
    bad_dates = ["2026-02-30", "2026-02-99", "2026-1-05", "05-01-2026", "2026-02-29",
                 "20260105", "", "2026-13-01", "2026-00-10"]
    for bad in bad_dates:
        r = srv.post("/api/batches", json={"article_id": 1, "antal": 5, "enhetspris_kr": "1.00", "datum": bad})
        assert r.status_code == 400, "datum {!r} must be 400, got {}".format(bad, r.status_code)
    assert srv.get("/api/articles/1/lager").json() == [], "no bad date may create a batch"
    fut = srv.post("/api/batches", json={"article_id": 1, "antal": 1, "enhetspris_kr": "1.00", "datum": "2031-01-04"})
    assert fut.status_code == 201, "a future date is legal (FR-16: no clock)"
    leap = srv.post("/api/batches", json={"article_id": 1, "antal": 1, "enhetspris_kr": "1.00", "datum": "2028-02-29"})
    assert leap.status_code == 201, "2028-02-29 is a real Gregorian date"


def test_batch_unknown_article_404_and_400_precedence(srv):
    """FR-17: valid body + ghost article → 404 nothing created; 400 outranks 404.

    F13 FIX-2 (screen F2): the ghost leg is now OBSERVABLE — this service
    starts factory-empty, so after the 404 for article_id 99 (an id the
    server-assigned 1,2,3... sequence never reaches here) the article list
    must still be [] and GET /api/shipments still []; a refused batch
    creates nothing, not even a silently materialised article or shipment.
    """
    ghost = srv.post("/api/batches", json={
        "article_id": 99, "antal": 5, "enhetspris_kr": "1.00", "datum": "2026-01-05"})
    assert ghost.status_code == 404
    assert isinstance(ghost.json(), dict) and "error" in ghost.json()
    both = srv.post("/api/batches", json={
        "article_id": 99, "antal": 0, "enhetspris_kr": "1.00", "datum": "2026-01-05"})
    assert both.status_code == 400, "field errors (400) take precedence over unknown-article 404"
    assert srv.get("/api/articles").json() == [], \
        "FR-17 'creates nothing': a ghost-article batch must not materialise an article either"
    assert srv.get("/api/shipments").json() == [], \
        "FR-17 'creates nothing': a refused batch writes no shipment row either"
