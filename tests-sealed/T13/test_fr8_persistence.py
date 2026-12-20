"""FR-8 — persistence in the SQLite file + seed/reset hygiene.

All three laddning tables live in the same BOSTADSRATT_DB file and survive a
server restart (acceptance #11: "persistence via a second TestClient on the
same DB file" — here a second server PROCESS on the same file, the T04
spawn_server idiom). POST /api/seed/reset additionally deletes ALL
laddningssessioner and laddstolpar rows and resets laddning_pris to "2.50",
its response posture byte-identical to the existing contract (FR-8).
"""


def test_fr8_survives_server_restart(lad, spawn_server, wfab_db):
    """Covers FR-8 / acceptance #11: stolpar, sessions and the POSTed price
    "3.75" read back UNCHANGED through a SECOND server process booted against
    the SAME WFAB_DB file — proving the rows live in SQLite, not in process
    memory."""
    sc = lad.worked_scenario()
    assert lad.pris_post("3.75").status_code == 200

    second = spawn_server(wfab_db)
    pris = second.get("/api/laddning/pris")
    assert pris.status_code == 200, pris.text
    assert pris.json() == {"pris_kr_per_kwh": "3.75"}, pris.text

    stolpar = second.get("/api/laddning/stolpar").json()
    assert [it["nummer"] for it in stolpar["items"]] == ["P1", "P2"], stolpar

    sessions = second.get("/api/laddning/sessions").json()["items"]
    assert [it["id"] for it in sessions] == [s["id"] for s in sc["sessions"]], sessions
    # priced at the persisted rate, not a fresh default
    assert [it["beraknad_kostnad"] for it in sessions] == [2.81, 45.0, 4.69], sessions


def test_fr8_seed_reset_wipes_laddning_and_price(lad):
    """Covers FR-8 / acceptance #11: after a full scenario POST /api/seed/reset
    answers 200 {"ok": true} (unchanged posture) and the very next GETs show
    stolpar [], sessions [], pris "2.50", statistik 2026-02 as empty-month
    zeros."""
    lad.worked_scenario()
    assert lad.pris_post("3.75").status_code == 200

    reset = lad.api.post("/api/seed/reset")
    assert reset.status_code == 200, (reset.status_code, reset.text)
    assert reset.json() == {"ok": True}, reset.text  # existing contract unchanged

    assert lad.stolpar_get().json() == {"items": []}, "reset must wipe stolpar"
    assert lad.sessions_get().json() == {"items": []}, "reset must wipe sessions"
    assert lad.pris_get().json() == {"pris_kr_per_kwh": "2.50"}, \
        "reset must restore the default pris"
    st = lad.statistik("2026-02").json()
    assert st["enheter"] == [] and st["totalt"] == {
        "antal_sessioner": 0, "forbrukt_kwh": "0.00", "kostnad_kr": 0.0}, st
