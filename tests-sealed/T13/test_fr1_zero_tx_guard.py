"""FR-1 — the ZERO-TRANSACTION guard (binding, mirrors the T04 zero-write rule;
clarifications §Laddning bokfors aldrig: "registret ar ett underlag, inte ett
flode").

No request under /api/laddning/* ever writes to or changes `transactions`
(nor bokslut/assumptions/units/members/rights). The check is byte-identical
snapshots of the acceptance-leg-10 rows (transactions: no filter, ar=2024,
ar=2025, kategori=avgift + redovisning/2024 + /2023 — seeded bokslut years)
taken BEFORE and AFTER the whole laddning scenario, exactly the T04 suite's
snapshot idiom.
"""
import json


def _sum_inflow(api):
    r = api.get("/api/transactions")
    assert r.status_code == 200, r.text
    data = r.json()
    assert "sum_inflow" in data, list(data.keys())
    return data["sum_inflow"]


def test_fr1_full_laddning_scenario_never_touches_books(lad, api, tx_snapshot):
    """Covers FR-1 / acceptance #10: run the WHOLE T13 scenario (creates,
    overlaps 409, backwards 400, re-price, statistik reads, a delete) — the
    transactions/redovisning snapshot is byte-identical before and after and
    sum_inflow is unchanged; no new kategori row entered the books."""
    before = tx_snapshot()
    inflow_before = _sum_inflow(api)

    sc = lad.worked_scenario()
    lad.session_create(1, 1, "2026-02-01T19:00", "2026-02-01T21:00", "1.00")  # 409
    lad.session_create(1, 1, "2026-02-01T18:00", "2026-02-01T17:00", "1.00")  # 400
    lad.session_create(99, 1, "2026-03-01T10:00", "2026-03-01T11:00", "1.00")  # 404
    assert lad.pris_post("3.75").status_code == 200
    assert lad.statistik("2026-02").status_code == 200
    assert lad.session_delete(sc["sessions"][2]["id"]).status_code == 204
    assert lad.stolpe_create("P3", 2).status_code == 201

    after = tx_snapshot()
    assert after == before, \
        "transactions/redovisning changed after laddning calls (auto-bokforing leak)"
    assert _sum_inflow(api) == inflow_before

    # and no transaction row anywhere mentions laddning
    rows = api.get("/api/transactions").json()
    rows = rows["items"] if isinstance(rows, dict) else rows
    assert not [t for t in rows
                if "laddning" in json.dumps(t, ensure_ascii=False).lower()], rows


def test_fr1_failed_laddning_writes_have_zero_side_effects(lad, tx_snapshot):
    """Covers FR-5 step 5 ("a 409 has zero side effects") + the guard's
    negative-path half: a battery of rejected writes (422 shapes, 404s, 400
    backwards, 409 overlap, 409 dup nummer, 404 session deletes) leaves the
    bokföring snapshot AND the laddning registers themselves byte-identical."""
    sc = lad.worked_scenario()
    tx_before = tx_snapshot()
    sessions_before = lad.sessions_get().text
    stolpar_before = lad.stolpar_get().text

    lad.session_post({"stolpe_id": 1, "enhet_id": 1, "start": "bad",
                      "slut": "2026-05-01T10:00", "forbrugt_kwh": "1.00"})   # 422
    lad.session_create(1, 99, "2026-05-01T10:00", "2026-05-01T11:00", "1.00")  # 404
    lad.session_create(1, 1, "2026-02-01T19:00", "2026-02-01T20:30", "1.00")   # 409
    lad.session_create(1, 1, "2026-05-01T12:00", "2026-05-01T09:00", "1.00")   # 400
    lad.stolpe_create("P1", None)                                              # 409 dup
    lad.session_delete(999)                                                    # 404

    assert tx_snapshot() == tx_before
    assert lad.sessions_get().text == sessions_before
    assert lad.stolpar_get().text == stolpar_before
