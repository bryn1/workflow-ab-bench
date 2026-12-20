"""E5 — a unit with laddning history stays deletable, the history survives with
beteckning null (FR-1's no-FK design made explicit).

`enhet_id` carries NO foreign key ON PURPOSE: laddning rows must NEVER enter
the existing DELETE /api/units/{id} 409 reference check (which counts only
rights + transactions) — E5 pins exactly that: a fresh unit WITH a charging
session still answers 204 on delete, and GET sessions/statistik keep the
history rows with "beteckning": null; DELETE of the session stays 204.
"""


def _fresh_unit_with_session(lad, api, beteckning="9/9"):
    """Create a unit (no rights/tx) via the EXISTING POST /api/units contract,
    a stolpe for it, and one March session. Returns (uid, session)."""
    resp = api.post("/api/units", json={
        "beteckning": beteckning, "area_tal": 10, "areal_m2": 50.0,
        "rum": 2, "vaning": 9, "upplatelsetyp": "tvva"})
    assert resp.status_code == 201, (resp.status_code, resp.text)
    uid = resp.json()["id"]
    assert lad.stolpe_create("P1", None).status_code == 201
    s = lad.session_create(1, uid, "2026-03-05T08:00", "2026-03-05T09:00", "3.00")
    assert s.status_code == 201, s.text
    return uid, s.json()


def test_e5_unit_with_laddning_history_is_deletable_204(lad, api):
    """Covers E5 / FR-1: after a session references a fresh unit, the EXISTING
    unit-delete contract still answers 204 (laddning rows are NOT counted by
    the 409 reference check that counts ONLY rights + transactions)."""
    uid, _ = _fresh_unit_with_session(lad, api)
    resp = api.delete(f"/api/units/{uid}")
    assert resp.status_code == 204, (resp.status_code, resp.text)


def test_e5_history_survives_with_null_beteckning(lad, api):
    """Covers E5 / FR-5 / FR-7: after the unit is deleted, GET sessions and
    GET statistik keep the history with "beteckning": null (read-time
    resolution, FR-5) and the session DELETE still answers 204."""
    uid, sess = _fresh_unit_with_session(lad, api)
    assert api.delete(f"/api/units/{uid}").status_code == 204

    items = lad.sessions_get().json()["items"]
    assert len(items) == 1, items
    assert items[0]["id"] == sess["id"] and items[0]["enhet_id"] == uid, items
    assert items[0]["beteckning"] is None, items

    st = lad.statistik("2026-03").json()
    assert st["enheter"] == [{"enhet_id": uid, "beteckning": None,
                              "antal_sessioner": 1, "forbrukt_kwh": "3.00",
                              "kostnad_kr": 7.5}], st

    assert lad.session_delete(sess["id"]).status_code == 204
