"""FR-3 completion leg + E5 — unit registration / deletion against generate.

Added at the pre-freeze fix pass (MC 13495 screen rows P1 false-green "FR-3
completes the set untested" and P2 false-green "E5 entirely unsealed"):

* FR-3 / acceptance #2 (the spec's own example): generate 2026-03 on 36 units
  -> 201 created:36; register a new unit; regenerate -> 200 created:1
  existing:36; the month then holds exactly 37 records, one per unit. An
  implementation whose re-generation never adds late-registered units must
  fail here.
* E5: a unit whose ONLY reference is its expected-fee records can be deleted;
  its frozen records (beteckning + amount) survive in GET expected and totals,
  stay mark-paid-able, and new generate runs skip the deleted unit — the new
  records must not use ON DELETE CASCADE against units, and must not enter the
  existing 409 delete rule. The unchanged side (a unit referenced by the books
  still 409s) is pinned too.

Existing-endpoint shapes pinned from clone HEAD 9a9402f (spec amendment A-4,
app/r_units.py): POST /api/units requires the full row
{beteckning, area_tal, areal_m2, rum, vaning, upplatelsetyp} -> 201 row
(duplicate beteckning 409); DELETE /api/units/{id} -> 204, or 409 while
rights/transactions reference the unit.
"""

_LATE_UNIT = {"beteckning": "9/9", "area_tal": 271, "areal_m2": 65.0,
              "rum": 3, "vaning": 9, "upplatelsetyp": "treva"}


def _register_unit(api, **overrides):
    """Register one unit via the EXISTING POST /api/units contract (A-4)."""
    body = dict(_LATE_UNIT, **overrides)
    resp = api.post("/api/units", json=body)
    assert resp.status_code == 201, (resp.status_code, resp.text)
    return resp.json()


def _expected(api, month, as_of):
    resp = api.get("/api/fees/expected", params={"month": month, "as_of": as_of})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_fr3_regenerate_completes_the_set_after_a_late_unit(fees, api, seed_units):
    """Covers FR-3 / acceptance #2: the re-generate CREATES the late-registered
    unit — 200 {"created":1,"existing":36} and exactly 37 records for the month,
    one of them the new unit's (frozen at the default 43.00 rate)."""
    first = fees.generate("2026-03")
    assert first.status_code == 201, first.text
    assert first.json() == {"created": len(seed_units), "existing": 0}, first.json()

    unit = _register_unit(api)

    second = fees.generate("2026-03")
    assert second.status_code == 200, second.text
    assert second.json() == {"created": 1, "existing": len(seed_units)}, second.json()

    items = _expected(api, "2026-03", "2026-03-10")["items"]
    assert len(items) == len(seed_units) + 1 == 37, len(items)
    late = [it for it in items if it["unit_id"] == unit["id"]]
    assert len(late) == 1, "expected exactly one record for the late unit: %r" % late
    assert late[0]["beteckning"] == unit["beteckning"], late[0]
    assert late[0]["amount"] == round(unit["areal_m2"] * 43.0, 2), late[0]


def test_e5_deleted_unit_expected_records_survive(fees, api, seed_units):
    """Covers E5 / FR-11: expected records must NOT cascade against units — the
    frozen row of a deleted unit keeps appearing in GET expected and totals, is
    still mark-paid-able (rule 1), and a re-generate does not re-add the deleted
    unit."""
    unit = _register_unit(api, beteckning="9/8")
    gen = fees.generate("2026-01")
    assert gen.status_code == 201, gen.text
    assert gen.json()["created"] == len(seed_units) + 1, gen.json()

    dele = api.delete(f"/api/units/{unit['id']}")
    assert dele.status_code in (200, 204), (dele.status_code, dele.text)

    data = _expected(api, "2026-01", "2026-01-10")
    rows = [it for it in data["items"] if it["unit_id"] == unit["id"]]
    assert len(rows) == 1, "deleted unit's frozen expected record must survive"
    assert rows[0]["beteckning"] == unit["beteckning"], rows[0]
    assert rows[0]["amount"] == round(unit["areal_m2"] * 43.0, 2), rows[0]
    assert len(data["items"]) == len(seed_units) + 1, len(data["items"])
    assert data["totals"]["antal_enheter"] == len(seed_units) + 1, data["totals"]

    marked = fees.mark_paid(unit["id"], "2026-01")
    assert marked.status_code == 200, (marked.status_code, marked.text)

    regen = fees.generate("2026-01")
    assert regen.status_code == 200, regen.text
    assert regen.json() == {"created": 0, "existing": len(seed_units) + 1}, regen.json()

    after = _expected(api, "2026-01", "2026-01-10")
    assert len(after["items"]) == len(seed_units) + 1, \
        "the deleted unit must not be re-added by a new generate run"
    surv = [it for it in after["items"] if it["unit_id"] == unit["id"]][0]
    assert surv["status"] == "betald", surv


def test_e5_unit_referenced_by_books_still_409(api, seed_units):
    """Covers E5 (unchanged side): deletion stays blocked (409) while the books
    reference the unit — the existing rule the spec pins unchanged. Every seeded
    unit carries seeded 2023-2025 avgift transactions, so it must 409."""
    resp = api.delete(f"/api/units/{seed_units[0]['id']}")
    assert resp.status_code == 409, (resp.status_code, resp.text)
