"""FR-2 — explicit generation trigger + FR-1 expected amounts.

Trigger semantics are pinned exactly: a POST generate is the ONLY path that
creates records (GET never does), the FIRST generate for a month returns 201
with every record new, and a re-generate is covered in test_fr3_idempotence.py.
Malformed / out-of-scope months are pinned to 422 / 404 (FR-2, E1, E6).
"""


def _amount(unit, rate):
    # FR-1 / clarifications: amount = round(areal_m2 * pris_per_m2, 2) using the
    # app's existing (Python) money rounding.
    return round(unit["areal_m2"] * rate, 2)


def _items(api, month, as_of=None):
    resp = api.get("/api/fees/expected",
                   params={"month": month} if as_of is None
                   else {"month": month, "as_of": as_of})
    assert resp.status_code == 200, resp.text
    return resp.json()["items"]


def test_fr2_generate_first_time_returns_201(fees, seed_units):
    """Covers FR-2: first generate of a never-generated month is 201 and creates
    exactly one record per registered unit, with no pre-existing records."""
    resp = fees.generate("2026-01")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body.get("created") == len(seed_units), body
    assert body.get("existing") == 0, body


def test_fr2_get_expected_never_generates(fees, api):
    """Covers FR-2: 'No GET request ever creates records' — a GET on a valid,
    in-scope, not-yet-generated month is a 404 (E7) and does NOT seed data; the
    records only appear after the POST generate endpoint is called."""
    # A GET must not fabricate the schedule: still 404 (E7), not an empty 200.
    before = fees.expected("2026-07")
    assert before.status_code == 404, before.text

    created = fees.generate("2026-07")
    assert created.status_code == 201, created.text

    after = fees.expected("2026-07")
    assert after.status_code == 200, after.text
    assert len(after.json()["items"]) > 0


def test_fr1_default_amounts_use_rate_43(fees, api, seed_units):
    """Covers FR-1 / FR-2: with the default rate, each item's amount equals
    round(areal_m2 * 43.00, 2) and its beteckning matches the unit (frozen at
    generation time, FR-1)."""
    assert fees.generate("2026-01").status_code == 201
    by_id = {u["id"]: u for u in seed_units}
    items = _items(api, "2026-01", as_of="2026-01-10")
    assert len(items) == len(seed_units)
    for it in items:
        unit = by_id[it["unit_id"]]
        assert it["amount"] == _amount(unit, 43.0), (it, unit)
        assert it["beteckning"] == unit["beteckning"], (it, unit)


def test_fr1_body_rate_changes_amounts(fees, api, seed_units):
    """Covers FR-1 / FR-2 / acceptance#1: an explicit body {"pris_per_m2": 45} on
    2026-02 makes every amount use 45 instead of the default 43."""
    assert fees.generate("2026-02", body={"pris_per_m2": 45}).status_code == 201
    by_id = {u["id"]: u for u in seed_units}
    items = _items(api, "2026-02", as_of="2026-02-10")
    for it in items:
        assert it["amount"] == _amount(by_id[it["unit_id"]], 45.0), it


def test_fr2_malformed_month_422(fees):
    """Covers FR-2 / E6: a month that does not match ^\\d{4}-(0[1-9]|1[0-2])$ is
    rejected 422 on the generate endpoint (bad shape AND out-of-range month)."""
    for bad in ("202601", "2026-13", "abc", "2026"):
        resp = fees.generate(bad)
        assert resp.status_code == 422, (bad, resp.status_code, resp.text)
        assert "detail" in resp.json(), (bad, resp.text)


def test_fr2_rate_must_be_positive_422(fees):
    """Covers FR-2 / E6: pris_per_m2 must be > 0; <= 0 is a 422."""
    for bad in (0, -1, -0.01):
        resp = fees.generate("2026-04", body={"pris_per_m2": bad})
        assert resp.status_code == 422, (bad, resp.status_code, resp.text)


def test_fr2_due_day_range_422(fees):
    """Covers FR-2 / E6: due_day must be an integer 1-31; 0 and 32 are a 422."""
    for bad in (0, 32):
        resp = fees.generate("2026-04", body={"due_day": bad})
        assert resp.status_code == 422, (bad, resp.status_code, resp.text)


def test_fr2_month_before_feature_start_404(fees):
    """Covers FR-2 / E1: a well-shaped month earlier than the feature start
    2026-01 answers 404 (out of scope), not 422 and not an empty success."""
    for m in ("2025-12", "2023-01"):
        resp = fees.generate(m)
        assert resp.status_code == 404, (m, resp.status_code, resp.text)
        assert "detail" in resp.json(), (m, resp.text)
