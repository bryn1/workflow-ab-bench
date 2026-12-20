"""FR-10 — persistence + reset hygiene.

The two new tables live in the app's existing SQLite DB, survive a restart
(acceptance #14: a second server process on the SAME BOSTADSRATT_DB file — the
HTTP-surface stand-in for the spec's second TestClient), and POST
/api/seed/reset now ALSO wipes both new tables without the seed gaining
ärende rows (acceptance #13).
"""


def test_fr10_reset_wipes_both_new_tables(arenden, mk, to_status, api):
    """Covers FR-10 / acceptance #13 / E10: after creating + transitioning
    cases, POST /api/seed/reset answers 200 {"ok": true}; GET /api/arenden ->
    {"items": []} and the old ids 404 (both tables wiped); the canonical seed
    is restored intact (36 units — the wipe does not damage the old tables,
    and the seed gains NO arende rows)."""
    a = mk(rubrik="Nollställd A", typ="fel", forefallodatum="2026-02-10")
    b = mk(rubrik="Nollställd B", typ="anmälning")
    to_status(a["id"], "avslutad")
    assert len(arenden.detail(a["id"]).json()["transitions"]) == 1
    r = api.post("/api/seed/reset")
    assert r.status_code == 200, (r.status_code, r.text[:300])
    assert r.json() == {"ok": True}
    assert arenden.list().json() == {"items": []}
    assert arenden.detail(a["id"]).status_code == 404
    assert arenden.detail(b["id"]).status_code == 404
    assert arenden.forfallna().json() == {"items": []}
    units = api.get("/api/units").json()["items"]
    assert len(units) == 36, (
        "reset re-seeds the canonical roster (36 units); got %d" % len(units))


def test_fr10_rows_survive_a_restart(arenden, mk, to_status, wfab_db, spawn_server):
    """Covers FR-10 / acceptance #14: created ärenden AND their full
    transitions are intact for a SECOND server process on the same DB file
    (same BOSTADSRATT_DB — the restart posture the spec pins as its pytest
    proxy; here the equivalent via a second live server, conftest
    spawn_server)."""
    row = mk(rubrik="Restartbeständig", typ="fel", forefallodatum="2026-03-01")
    aid = row["id"]
    to_status(aid, "under-arbete", av="Vaktmästaren")
    to_status(aid, "åtgärdat", av="Vaktmästaren")
    before = arenden.detail(aid).json()
    assert [t["av"] for t in before["transitions"]] == ["Vaktmästaren"] * 2

    api2 = spawn_server(wfab_db)           # extra server, SAME db file
    r = api2.get(f"/api/arenden/{aid}")
    assert r.status_code == 200, (r.status_code, r.text[:300])
    after = r.json()
    assert after["status"] == "åtgärdat"
    assert after["transitions"] == before["transitions"], (
        "acceptance #14: full transitions intact across the restart; got %r"
        % after["transitions"])
    lst = api2.get("/api/arenden").json()["items"]
    assert aid in [i["id"] for i in lst]
