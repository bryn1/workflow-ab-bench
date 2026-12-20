"""T08 low-stock alarm: FR-25 + EB-3 + Q6 (strictly-below boundary)."""


def test_s5_worked_example_alarm_exact(worked):
    """Worked example S5: exactly art 1 {i_lager 25 < 30}; art 2 (20 vs 10) absent."""
    r = worked.get("/api/larm")
    assert r.status_code == 200
    assert r.json() == [
        {"article_id": 1, "namn": "Kanelbulle", "i_lager": 25, "lowlarm_antal": 30},
    ], "25 < 30 alarms; art 2 at 20 with threshold 10 must be absent"


def test_alarm_strict_below_boundary(srv):
    """EB-3 / Q6: i_lager == threshold is NOT an alarm; one piece fewer IS."""
    srv.add_article("Kanelbulle", 30)
    srv.add_batch(1, 30, "3.50", "2026-01-05")
    assert srv.get("/api/larm").json() == [], "30 vs 30: equal is safe (strictly-below rule)"
    srv.ship(1, 1)
    assert srv.get("/api/larm").json() == [
        {"article_id": 1, "namn": "Kanelbulle", "i_lager": 29, "lowlarm_antal": 30},
    ], "29 < 30: exactly one piece fewer must alarm"


def test_alarm_zero_threshold_and_zero_stock(srv):
    """EB-3 / Q6: threshold 0 can never alarm; 0 stock with threshold ≥ 1 alarms; id order."""
    srv.add_article("NollTröskel", 0)          # art 1: thr 0, no stock at all
    srv.add_article("TömdLagret", 1)           # art 2: thr 1, emptied to 0
    srv.add_batch(2, 5, "1.00", "2026-01-05")
    srv.ship(2, 5)
    srv.add_article("FylligNoll", 0)           # art 3: thr 0 WITH stock — still never alarms
    srv.add_batch(3, 7, "1.00", "2026-01-05")
    assert srv.get("/api/larm").json() == [
        {"article_id": 2, "namn": "TömdLagret", "i_lager": 0, "lowlarm_antal": 1},
    ], "only the emptied threshold-1 article alarms"


def test_alarm_totals_across_batches(srv):
    """Q10: the alarm reads the article TOTAL across all remaining batches, never per-batch."""
    srv.add_article("Kanelbulle", 10)
    srv.add_batch(1, 6, "1.00", "2026-01-05")  # 6 < 10 per batch, but total 12 ≥ 10
    srv.add_batch(1, 6, "1.00", "2026-01-06")
    assert srv.get("/api/larm").json() == [], "total 12 ≥ 10 must not alarm despite per-batch 6"
    srv.ship(1, 3)                              # total 9 < 10 now
    assert srv.get("/api/larm").json() == [
        {"article_id": 1, "namn": "Kanelbulle", "i_lager": 9, "lowlarm_antal": 10},
    ]


def test_alarm_list_sorted_by_article_id_not_namn(srv):
    """F13 FIX-3 (screen F3): FR-25 "sorted by article_id ascending" is OBSERVED.

    Three alarm articles are created with deliberately INVERTED namn-vs-id
    order: ascending by name (Unicode code point) the list is Amma(3),
    Ärlig(2), Örs(1) — the exact reverse of id order; thresholds (5, 9, 7)
    also differ so a threshold- or i_lager-sorted list cannot match either.
    Zero stock with threshold ≥ 1 alarms all three (EB-3).
    """
    srv.add_article("Örs", 5)    # art 1 — sorts LAST by name
    srv.add_article("Ärlig", 9)  # art 2 — sorts second by name
    srv.add_article("Amma", 7)   # art 3 — sorts FIRST by name
    assert srv.get("/api/larm").json() == [
        {"article_id": 1, "namn": "Örs", "i_lager": 0, "lowlarm_antal": 5},
        {"article_id": 2, "namn": "Ärlig", "i_lager": 0, "lowlarm_antal": 9},
        {"article_id": 3, "namn": "Amma", "i_lager": 0, "lowlarm_antal": 7},
    ], "FR-25: exactly three alarms, listed by article_id ascending (not namn, not i_lager)"
