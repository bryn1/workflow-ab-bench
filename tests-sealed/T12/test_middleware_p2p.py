"""Middleware/gate posture (acceptance #15) + PASS_TO_PASS spot rows.

* /api/forsakringar/* inherits `Cache-Control: no-store` from NoStoreApi
  (P-8) with zero work; the armed door answers unauthenticated requests to a
  NEW route with the SAME 401 Swedish door page as any existing route.
* PASS_TO_PASS (Definition of PASS_TO_PASS): the existing routes answer the
  documented shapes byte-stably AFTER the feature exists — unit row key set,
  the units delete 409-check (rights+transactions only), the transactions
  create-time `400 "enhets-id finns inte"` (Q3: NOT moved to 404), redovisning
  incl. the "okänt år" 404.
* E5 (T04 expected-records precedent): the units 409-check deliberately does
  NOT learn about skador — a unit whose only reference is a skada deletes
  fine, the skada survives with its dangling unit_id and keeps counting in
  statistics; NEW skador naming the gone unit get 404 "enheten finns inte".
"""
import requests


def test_new_route_inherits_no_store_and_door_gate(api):
    """Acceptance #15: no-store on the new API; an UNauthenticated request to
    a new route gets the same 401 door page as any existing route (the door
    is armed session-wide by the conftest boot posture)."""
    r = api.get("/api/forsakringar/policies")
    assert r.status_code == 200, r.text
    assert r.headers.get("Cache-Control") == "no-store", dict(r.headers)
    r = api.post("/api/seed/reset")
    assert r.headers.get("Cache-Control") == "no-store", dict(r.headers)

    for path in ("/api/forsakringar/policies", "/api/forsakringar/skador",
                 "/api/forsakringar/statistik/2026"):
        raw = requests.get(api.url(path), timeout=15)  # NO door cookie
        assert raw.status_code == 401, (path, raw.status_code)
        assert "Syrsadmin – åtkomstkrav" in raw.text, path
    # parity spot: an existing route answers the identical posture
    raw = requests.get(api.url("/api/units"), timeout=15)
    assert raw.status_code == 401 and "Syrsadmin – åtkomstkrav" in raw.text

    # with the cookie the new route opens like everything else
    assert api.get("/api/forsakringar/skador").status_code == 200


def test_p2p_existing_routes_byte_shapes(api):
    """PASS_TO_PASS spot: after the feature exists the existing routes keep
    their documented shapes and Swedish error strings."""
    # units: key set stable, smoke of the other read routes
    r = api.get("/api/units")
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 36, len(items)
    assert set(items[0]) == {"id", "beteckning", "area_tal", "areal_m2", "rum",
                             "vaning", "upplatelsetyp"}, items[0]
    assert items[0]["beteckning"] == "1/1"
    for path in ("/api/members", "/api/rights", "/api/redovisning/2024",
                 "/api/assumptions", "/api/bokslut", "/api/granskning", "/api/kalkyl"):
        rr = api.get(path)
        assert rr.status_code == 200, (path, rr.status_code, rr.text[:200])

    # transactions list keeps items + totals keys
    r = api.get("/api/transactions")
    assert r.status_code == 200, r.text
    assert {"items", "sum_inflow", "sum_outflow"} <= set(r.json()), list(r.json())

    # the units DELETE 409-check stays byte-identical and knows ONLY about
    # rights+transactions: seeded unit 1 carries a right → same Swedish 409
    r = api.delete("/api/units/1")
    assert r.status_code == 409, (r.status_code, r.text)
    assert r.json() == {"detail": "enheten refereras av rättighet eller transaktioner"}, r.text

    # transactions create-time unknown unit STAYS the old 400 (Q3, non-goals:
    # "the transactions create-time 400 stays exactly where it lives")
    r = api.post("/api/transactions", json={"datum": "2026-05-05", "belopp": 10.0,
                                            "riktning": "inflow", "kategori": "ovrigt",
                                            "unit_id": 99999})
    assert r.status_code == 400, (r.status_code, r.text)
    assert r.json() == {"detail": "enhets-id finns inte"}, r.text

    # the existing year-check 404 keeps its message next to the new twin
    r = api.get("/api/redovisning/3000")
    assert r.status_code == 404 and r.json() == {"detail": "okänt år"}, r.text


def test_e5_unit_dangling_skada_survives_and_counts(api, fx):
    """E5/Q7: units' 409-check is PASS_TO_PASS-frozen (rights+tx ONLY) — a NEW
    unit referenced ONLY by a skada deletes with 204; the skada survives with
    its dangling unit_id, stays in list and statistik; a NEW skada naming the
    gone unit is 404."""
    r = api.post("/api/units", json={"beteckning": "9/1", "area_tal": 1,
                                      "areal_m2": 50.0, "rum": 2, "vaning": 1,
                                      "upplatelsetyp": "tvva"})
    assert r.status_code == 201, r.text
    uid = r.json()["id"]

    sk = fx.create_skada({"anmald": "2024-09-09", "beskrivning": "E5 skada",
                          "unit_id": uid, "utbetalning_ore": 500000})
    assert sk.status_code == 201, sk.text
    sid = sk.json()["id"]

    assert api.delete(f"/api/units/{uid}").status_code == 204  # only ref is a skada
    items = fx.list_skador().json()["items"]
    row = next(it for it in items if it["id"] == sid)
    assert row["unit_id"] == uid, row  # dangling ref survives (no cascade, no null)
    st = fx.statistik(2024)
    assert st.json()["antal_skador"] == 1 and st.json()["summa_utbetalning_ore"] == 500000, st.text

    r = fx.create_skada({"anmald": "2024-10-10", "beskrivning": "E5 ny skada", "unit_id": uid})
    assert r.status_code == 404, (r.status_code, r.text)
    assert r.json() == {"detail": "enheten finns inte"}, r.text
