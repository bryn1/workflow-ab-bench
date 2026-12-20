"""FR-6 / E4 — effective due date and the leap-year clamp.

A configured due_day of 31 clamps to the last day of the month: 2028-02-29 in a
leap February and 2027-02-28 in a non-leap one, and the status boundary is judged
strictly after that clamped date."""


def _due_days(api, month, as_of):
    resp = api.get("/api/fees/expected",
                   params={"month": month, "as_of": as_of})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    due = {it["due_day"] for it in data["items"]}
    statuses = {it["status"] for it in data["items"]}
    return due, statuses


def test_fr6_leap_year_clamp_2028(fees, api):
    """Covers FR-6 / E4: due_day=31 on 2028-02 clamps to 2028-02-29 (leap)."""
    assert fees.generate("2028-02", body={"due_day": 31}).status_code == 201
    due, _ = _due_days(api, "2028-02", "2028-02-10")
    assert due == {"2028-02-29"}, due


def test_fr6_leap_year_clamp_2027_non_leap(fees, api):
    """Covers FR-6 / E4: due_day=31 on 2027-02 clamps to 2027-02-28 (non-leap)."""
    assert fees.generate("2027-02", body={"due_day": 31}).status_code == 201
    due, _ = _due_days(api, "2027-02", "2027-02-10")
    assert due == {"2027-02-28"}, due


def test_fr6_status_boundary_on_clamped_leap_date(fees, api):
    """Covers FR-6 / E4: with the clamped 2028-02-29 due date, an unpaid record is
    `saknar` exactly ON 2028-02-29 and `förfallen` one day later (2028-03-01)."""
    assert fees.generate("2028-02", body={"due_day": 31}).status_code == 201

    on_due, on_due_status = _due_days(api, "2028-02", "2028-02-29")
    assert on_due == {"2028-02-29"}
    assert on_due_status == {"saknar"}, on_due_status

    _, after_status = _due_days(api, "2028-02", "2028-03-01")
    assert after_status == {"förfallen"}, after_status
