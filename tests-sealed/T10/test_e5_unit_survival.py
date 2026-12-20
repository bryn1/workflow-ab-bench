"""E5 — a unit deleted while in kö (pinned reading, clarifications "Unit
deleted while in kö"). Covers acceptance leg 11.

Pinned: the queue row SURVIVES (no FK, no cascade, no change to the existing
delete rule); it reads with beteckning null (unit_id kept), still counts in
statistik, and remains offerable + acceptable — beteckning stays null through
accept. The API must never 500 on a deleted unit.

The unit under test is a freshly registered one (T04 idiom): every SEEDED
unit carries seeded avgift transactions, so seeded units stay 409-protected —
that unchanged side is pinned in test_fr11_p2p.py.
"""
from conftest import assert_detail, items_of

_NEW_UNIT = {"beteckning": "9/9", "area_tal": 271, "areal_m2": 65.0,
             "rum": 3, "vaning": 9, "upplatelsetyp": "treva"}


def _register_unit(api, **overrides):
    """Register one unit via the EXISTING POST /api/units contract (clone HEAD
    9a9402f, app/r_units.py)."""
    body = dict(_NEW_UNIT, **overrides)
    resp = api.post("/api/units", json=body)
    assert resp.status_code == 201, (resp.status_code, resp.text)
    return resp.json()


def test_unit_delete_204_and_ko_row_survives_offerable(park, api):
    """Covers E5 + acceptance leg 11: parking never enters the unit-delete 409
    check (DELETE -> 204 with a live kö row); the row survives with
    beteckning null / unit_id kept; it can be offered AND accepted, and the
    place carries the null beteckning through accept — no 500 anywhere."""
    unit = _register_unit(api)
    j = park.join(unit["id"], "bil", "2026-01-05")
    assert j.status_code == 201, j.text
    ko_id = j.json()["id"]

    dele = api.delete(f"/api/units/{unit['id']}")
    assert dele.status_code == 204, (dele.status_code, dele.text)

    row = {it["id"]: it for it in items_of(park.ko())}[ko_id]
    assert row["unit_id"] == unit["id"], row
    assert row["beteckning"] is None, \
        "deleted unit reads with null designation (E5): %r" % row
    assert row["status"] == "ko", row

    p1 = park.create_plats("P1", "bil", 25000).json()["id"]
    r = park.erbjud(p1)
    assert r.status_code == 201, r.text
    assert r.json() == {"plats_id": p1, "yta": "bil", "ko_id": ko_id,
                        "unit_id": unit["id"], "beteckning": None,
                        "status": "erbjuden"}, r.json()

    r = park.accept(p1)
    assert r.status_code == 200, r.text
    assert r.json() == {"plats_id": p1, "ko_id": ko_id, "unit_id": unit["id"],
                        "beteckning": None, "status": "kopplad"}, r.json()
    plats = {it["nummer"]: it for it in items_of(park.plats())}
    assert plats["P1"]["status"] == "kopplad", plats["P1"]
    assert plats["P1"]["unit_id"] == unit["id"] and plats["P1"]["beteckning"] is None, \
        "E5: beteckning stays null through accept: %r" % plats["P1"]


def test_deleted_units_ko_row_counts_in_statistik(park, api):
    """Covers E5 + acceptance leg 11 (stats side): the surviving row is a
    full kö member — antal_i_ko and väntetid count it exactly like any row."""
    unit = _register_unit(api, beteckning="9/8")
    assert park.join(unit["id"], "bil", "2026-01-05").status_code == 201
    assert api.delete(f"/api/units/{unit['id']}").status_code == 204

    r = park.statistik(as_of="2026-01-10")
    assert r.status_code == 200, r.text
    bil_ko = r.json()["kor"][0]
    assert bil_ko["antal_i_ko"] == 1, bil_ko
    assert bil_ko["vantetid_dagar_max"] == 5, bil_ko
    assert bil_ko["vantetid_dagar_medel"] == 5.0, bil_ko
