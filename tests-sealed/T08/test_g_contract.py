"""T08 contract hygiene: FR-2, FR-3, FR-4, FR-15/FR-21 money-as-string.

Money legs assert the JSON TEXT fields as EXACT two-decimal strings — a float
implementation cannot pass them (type and rounding both pinned).
"""

import re

MONEY_RE = re.compile(r"^[0-9]+\.[0-9]{2}$")


def test_money_is_exact_strings_never_floats(srv):
    """FR-15/FR-21/Q8: öre arithmetic rendered exactly; string type pinned end to end."""
    srv.add_article("Kanelbulle", 0)
    srv.add_batch(1, 3, "0.10", "2026-01-05")     # 3 × 10 öre = 30 öre → "0.30"
    srv.add_batch(1, 40, "4.25", "2026-01-06")    # 40 × 425 öre = 17000 öre → "170.00"
    srv.add_batch(1, 7, "0.01", "2026-01-07")     # 7 × 1 öre = 7 öre → "0.07"
    s1 = srv.ship(1, 3)
    assert isinstance(s1["cogs_kr"], str) and s1["cogs_kr"] == "0.30"
    assert s1["lines"][0]["kostnad_kr"] == "0.30"
    s2 = srv.ship(1, 40)
    assert s2["cogs_kr"] == "170.00"
    s3 = srv.ship(1, 7)
    assert s3["cogs_kr"] == "0.07" and s3["lines"][0]["kostnad_kr"] == "0.07"
    for field in ("cogs_kr",):
        assert MONEY_RE.match(s1[field])
    listed = srv.get("/api/shipments").json()
    for ship_row in listed:
        assert isinstance(ship_row["cogs_kr"], str) and MONEY_RE.match(ship_row["cogs_kr"])
        for line in ship_row["lines"]:
            assert isinstance(line["kostnad_kr"], str) and MONEY_RE.match(line["kostnad_kr"])
            assert isinstance(line["enhetspris_kr"], str) and MONEY_RE.match(line["enhetspris_kr"])


def test_content_types_json_and_204(srv):
    """FR-3: every non-empty response is application/json; the 204 delete has no body."""
    srv.add_article("Kanelbulle", 0)

    def ct(r):
        return (r.headers.get("Content-Type") or "").lower()

    for r in (
        srv.get("/api/articles"),                       # 200
        srv.get("/api/articles/1"),                     # 200
        srv.get("/api/articles/1/lager"),               # 200
        srv.get("/api/shipments"),                      # 200
        srv.get("/api/larm"),                           # 200
        srv.post("/api/articles", json={"namn": "Kanelbulle", "lowlarm_antal": 0}),  # 409
        srv.post("/api/articles", json={"namn": "", "lowlarm_antal": 0}),            # 400
        srv.get("/api/articles/999"),                   # 404
        srv.post("/api/shipments", json={"article_id": 1, "antal": 1}),              # 409 shortage
    ):
        assert r.status_code >= 200
        assert "application/json" in ct(r), "status {} Content-Type {!r}".format(r.status_code, r.headers.get("Content-Type"))
        assert r.content, "non-204 responses carry a body"
    srv.add_batch(1, 2, "1.00", "2026-01-05")
    srv.ship(1, 2)
    d = srv.delete("/api/articles/1")
    assert d.status_code == 204
    assert d.content == b"", "successful DELETE is 204 with no body"


def _capture_sequence(srv):
    """The full seed + worked-example call sequence; returns (status, bytes) per call."""
    calls = []

    def log(r):
        calls.append((r.status_code, r.content))
        return r

    log(srv.post("/api/articles", json={"namn": "Kanelbulle", "lowlarm_antal": 30}))
    log(srv.post("/api/articles", json={"namn": "Kardemummabulle", "lowlarm_antal": 10}))
    log(srv.post("/api/batches", json={"article_id": 1, "antal": 100, "enhetspris_kr": "3.50", "datum": "2026-01-05"}))
    log(srv.post("/api/batches", json={"article_id": 1, "antal": 50, "enhetspris_kr": "4.00", "datum": "2026-01-05"}))
    log(srv.post("/api/batches", json={"article_id": 1, "antal": 40, "enhetspris_kr": "4.25", "datum": "2026-01-12"}))
    from conftest import SEED_CSV
    log(srv.import_csv(SEED_CSV))
    log(srv.post("/api/shipments", json={"article_id": 1, "antal": 130}))   # S1
    log(srv.post("/api/shipments", json={"article_id": 1, "antal": 45}))    # S2
    log(srv.post("/api/shipments", json={"article_id": 2, "antal": 30}))    # S3
    log(srv.post("/api/shipments", json={"article_id": 1, "antal": 30}))    # S4 shortage
    for path in ("/api/articles", "/api/articles/1/lager", "/api/articles/2/lager",
                 "/api/shipments", "/api/larm"):
        log(srv.get(path))                                                    # S5+S7+S8 reads
    return calls


def test_restart_persists_and_wipe_resets(srv):
    """FR-2: all state survives stop/restart on the same DB; a wiped path is factory-empty."""
    srv.add_article("Kanelbulle", 30)
    srv.add_batch(1, 100, "3.50", "2026-01-05")
    srv.add_batch(1, 50, "4.00", "2026-01-05")
    srv.ship(1, 130)
    paths = ("/api/articles", "/api/articles/1/lager", "/api/shipments", "/api/larm")
    before = [(p, srv.get(p).status_code, srv.get(p).content) for p in paths]
    srv.restart()  # same DB file — nothing wiped
    after = [(p, srv.get(p).status_code, srv.get(p).content) for p in paths]
    assert after == before, "state must survive a stop/restart against the same LAGERFIFO_DB"
    srv.restart(wipe_db=True)  # fresh path (FR-2 reset / spec §Reset)
    for p in ("/api/articles", "/api/shipments", "/api/larm"):
        r = srv.get(p)
        assert r.status_code == 200 and r.json() == [], "wiped service must be factory-empty at " + p


def test_replay_is_byte_identical(srv):
    """FR-4: the whole sequence replayed on an identically seeded (wiped) DB → byte-identical."""
    first = _capture_sequence(srv)
    srv.restart(wipe_db=True)
    second = _capture_sequence(srv)
    assert first == second, "no clock, no randomness: replayed calls must return byte-identical responses"
