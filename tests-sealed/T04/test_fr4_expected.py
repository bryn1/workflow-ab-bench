"""FR-4 / E1 / E6 / E7 — expected-list endpoint contract.

Exact JSON shape, unit_id-ascending order, totals arithmetic recomputed in the
test, the default due day, and the error postures: bad month / bad as_of -> 422,
month before feature start -> 404, valid-but-never-generated month -> 404.

Pre-freeze fix pass (MC 13495, screen P3 false-green row): the totals
recompute uses STRICT equality on the API's own returned floats (same
summation posture as the API) — the clarifications pin totals as exact sums of
the stored per-record amounts, "never re-rounded", so the old abs_tol=0.01
window let a re-rounded/drifted total pass (spec amendment A-8). If a recorded
reference run ever shows order-dependent float noise, relax to abs_tol=1e-6 AT
FREEZE and note it on the seal — 0.01 is retired.
"""

EXPECTED_KEYS = {"unit_id", "beteckning", "amount", "due_day", "status"}
TOTALS_KEYS = {
    "antal_enheter", "antal_betalda", "antal_forfallna", "antal_saknar",
    "forvantat_kr", "betald_kr", "forfallen_kr", "saknar_kr",
}


def test_fr4_exact_shape_order_and_totals(fees, api, seed_units):
    """Covers FR-4: exact top-level keys, each item exactly the 5 pinned keys,
    items sorted by unit_id ascending, the default due day is the 26th, and every
    totals value recomputed from the items matches the API totals."""
    assert fees.generate("2026-01").status_code == 201
    resp = fees.expected("2026-01", as_of="2026-01-10")
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert set(data.keys()) == {"month", "items", "totals"}, data.keys()
    assert data["month"] == "2026-01"

    items = data["items"]
    assert len(items) == len(seed_units)
    for it in items:
        assert set(it.keys()) == EXPECTED_KEYS, it
        assert it["status"] in {"betald", "förfallen", "saknar"}, it
        # default due_day 26 -> effective due 2026-01-26 (FR-6, no clamp needed)
        assert it["due_day"] == "2026-01-26", it

    ids = [it["unit_id"] for it in items]
    assert ids == sorted(ids), "items not sorted by unit_id ascending"

    # No 2026 avgift inflows in the seed and as_of is before the due date, so
    # every record is `saknar` (FR-5 rule 4).
    betald = [it for it in items if it["status"] == "betald"]
    forfallna = [it for it in items if it["status"] == "förfallen"]
    saknar = [it for it in items if it["status"] == "saknar"]

    t = data["totals"]
    assert set(t.keys()) == TOTALS_KEYS, t.keys()
    assert t["antal_enheter"] == len(items)
    assert t["antal_betalda"] == len(betald)
    assert t["antal_forfallna"] == len(forfallna)
    assert t["antal_saknar"] == len(saknar)
    assert t["antal_betalda"] + t["antal_forfallna"] + t["antal_saknar"] == t["antal_enheter"]

    def s(rows):
        return sum(it["amount"] for it in rows)

    # STRICT equality, same summation posture as the API (clarification
    # "Rounding": exact sums of stored amounts, never re-rounded; A-8).
    assert t["forvantat_kr"] == s(items)
    assert t["betald_kr"] == s(betald)
    assert t["forfallen_kr"] == s(forfallna)
    assert t["saknar_kr"] == s(saknar)
    # As-of before due date with no inflows: everything is saknar.
    assert t["antal_saknar"] == len(items)
    assert t["saknar_kr"] == t["forvantat_kr"]


def test_fr4_month_before_feature_start_404(fees):
    """Covers FR-4 / E1: a well-shaped month before feature start 2026-01 -> 404."""
    for m in ("2025-12", "2024-06"):
        resp = fees.expected(m)
        assert resp.status_code == 404, (m, resp.status_code, resp.text)
        assert "detail" in resp.json(), (m, resp.text)


def test_fr4_never_generated_month_404(fees):
    """Covers FR-4 / E7: a valid in-scope month with zero generated records -> 404
    (never an empty 200 list)."""
    resp = fees.expected("2026-09")
    assert resp.status_code == 404, resp.text
    assert "detail" in resp.json(), resp.text


def test_fr4_missing_or_invalid_month_422(api):
    """Covers FR-4 / E6: a missing month and a malformed month on the expected
    endpoint are both 422."""
    missing = api.get("/api/fees/expected")
    assert missing.status_code == 422, (missing.status_code, missing.text)
    for bad in ("abc", "202613", "2026"):
        resp = api.get("/api/fees/expected", params={"month": bad})
        assert resp.status_code == 422, (bad, resp.status_code, resp.text)


def test_fr4_invalid_as_of_422(fees):
    """Covers FR-4 / E6: with a valid month, a malformed as_of is a 422 (the as_of
    guard is what makes status derivation deterministic for tests)."""
    assert fees.generate("2026-01").status_code == 201
    for bad in ("2026-13-40", "not-a-date", "20260110"):
        resp = fees.expected("2026-01", as_of=bad)
        assert resp.status_code == 422, (bad, resp.status_code, resp.text)
