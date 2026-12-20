"""FR-11 / E8 — seed/reset hygiene AND the restart-persistence leg.

Both FR-11 legs live in this file since the pre-freeze fix pass (MC 13495,
screen contract-gap row "acceptance #9 persistence leg unsealed"):

* reset hygiene (E8): a generated month that answered 200 must answer 404
  again after POST /api/seed/reset — the follow-up records are cleared with
  the rest of the seed.
* persistence (FR-11 / acceptance #9): expected records live in the app's
  SQLite file (BOSTADSRATT_DB) and survive a server restart — asserted here
  by spawning a SECOND server process on a free loopback port against the
  SAME WFAB_DB file (conftest `spawn_server`, amendment A-5): the
  HTTP-surface equivalent of the spec's "new TestClient on the same DB
  file". The harness still owns the primary server; the extra process is
  torn down at test teardown."""


def test_fr11_seed_reset_clears_expected_records(fees, api):
    """Covers FR-11 / E8: after generate, /api/seed/reset removes the expected
    records so the same month is again a never-generated 404."""
    assert fees.generate("2026-01").status_code == 201
    assert fees.expected("2026-01").status_code == 200  # generated -> 200

    reset = api.post("/api/seed/reset")
    assert reset.status_code == 200, (reset.status_code, reset.text)

    after = fees.expected("2026-01")
    assert after.status_code == 404, (
        "seed/reset must wipe expected-fee records; got %s: %s"
        % (after.status_code, after.text)
    )


def test_fr11_survives_server_restart(fees, seed_units, spawn_server, wfab_db):
    """Covers FR-11 persistence / acceptance #9: records generated (and a manual
    mark) through the first server read back through a SECOND server process
    booted against the SAME DB file — proving they live in SQLite, not in
    process memory (a restart survives)."""
    assert fees.generate("2026-01").status_code == 201
    uid = seed_units[0]["id"]
    assert fees.mark_paid(uid, "2026-01").status_code == 200

    second = spawn_server(wfab_db)
    resp = second.get("/api/fees/expected",
                      params={"month": "2026-01", "as_of": "2026-01-10"})
    assert resp.status_code == 200, (resp.status_code, resp.text)
    data = resp.json()
    assert len(data["items"]) == len(seed_units), (
        "the new server must read the SAME expected-fee records; got %d items"
        % len(data["items"])
    )
    row = next(it for it in data["items"] if it["unit_id"] == uid)
    assert row["status"] == "betald", (
        "manual mark must survive into a fresh server process: %r" % row
    )
