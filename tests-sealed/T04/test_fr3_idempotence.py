"""FR-3 / E2 — re-generation is idempotent and completes the set.

A second generate for an already-generated month returns 200 (not 201), creates
zero duplicates, does NOT rewrite frozen records, and only adds units registered
since the last run. A HIGHER rate on a re-run never touches existing amounts.
"""


def _amount(unit, rate):
    return round(unit["areal_m2"] * rate, 2)


def _expected_items(api, month, as_of):
    resp = api.get("/api/fees/expected",
                   params={"month": month, "as_of": as_of})
    assert resp.status_code == 200, resp.text
    return resp.json()["items"]


def test_fr3_regenerate_is_200_with_no_duplicates(fees, api, seed_units):
    """Covers FR-3: a second generate of 2026-03 is 200, creates 0 new records,
    reports the prior count as `existing`, and yields exactly one record per unit
    (no duplicate (unit_id, month) pair)."""
    first = fees.generate("2026-03")
    assert first.status_code == 201, first.text
    assert first.json() == {"created": len(seed_units), "existing": 0}, first.json()

    second = fees.generate("2026-03")
    assert second.status_code == 200, second.text
    body = second.json()
    assert body == {"created": 0, "existing": len(seed_units)}, body

    items = _expected_items(api, "2026-03", as_of="2026-03-10")
    ids = [it["unit_id"] for it in items]
    assert len(ids) == len(seed_units), len(ids)
    assert len(set(ids)) == len(ids), "duplicate (unit_id, month) record present"


def test_fr3_third_run_with_higher_rate_changes_nothing(fees, api, seed_units):
    """Covers FR-3 / E2: a third generate carrying a HIGHER rate creates 0 records
    and leaves every frozen amount exactly as it was frozen on the first run."""
    assert fees.generate("2026-03").status_code == 201
    frozen_before = {
        it["unit_id"]: it["amount"]
        for it in _expected_items(api, "2026-03", as_of="2026-03-10")
    }

    third = fees.generate("2026-03", body={"pris_per_m2": 99.0})
    assert third.status_code == 200, third.text
    assert third.json() == {"created": 0, "existing": len(seed_units)}, third.json()

    frozen_after = {
        it["unit_id"]: it["amount"]
        for it in _expected_items(api, "2026-03", as_of="2026-03-10")
    }
    assert frozen_after == frozen_before
    # And they really are the 43.0 amounts, not the 99.0 rate.
    by_id = {u["id"]: u for u in seed_units}
    for uid, amt in frozen_after.items():
        assert amt == _amount(by_id[uid], 43.0), (uid, amt)
