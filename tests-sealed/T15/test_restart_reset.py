"""Persistence and the id-counter lifecycle across process boundaries:
restart byte-identity (A-17/FR-20), counter continuation max+1 (A-16
step 24, FR-14(b)), the file-wipe factory reset including the dead-counter
rule (FR-2, FR-14(d)) and POST /api/seed/reset (A-18/FR-19/Q6) — the reset
state must be API-indistinguishable from a never-used fresh database.
Covers FR-2, FR-8, FR-14, FR-19, FR-20, A-7, A-16, A-17, A-18, E7, Q6."""

from conftest import assert_json_ints, assert_kvitto_row, empty_report, replay


def _snapshot(srv):
    """Raw (status, bytes) of every read endpoint, for byte-identity legs."""
    return [
        ("list", srv.kvitton()),
        ("kassan", srv.kassan()),
        ("dagsslut-0309", srv.dagsslut("2026-03-09")),
        ("dagsslut-0310", srv.dagsslut("2026-03-10")),
        ("dagsslut-0311", srv.dagsslut("2026-03-11")),
        ("dagsslut-empty", srv.dagsslut("2026-03-12")),
        ("row-1", srv.kvitto(1)),
        ("row-11", srv.kvitto(11)),
        ("row-12-404", srv.kvitto(12)),
    ]


def test_a17_restart_state_is_byte_identical(srv):
    """Covers FR-8, FR-17, FR-18, FR-20, A-17 — after §Data steps 1–22, stop
    the service and start it again against the same KASSAN_DB file: every
    list, detail and report reads back BYTE-IDENTICAL (status and raw body,
    captured before the restart and compared raw after)."""
    replay(srv, through=22)
    before = [(name, r.status_code, r.content) for name, r in _snapshot(srv)]

    srv.restart()  # same KASSAN_DB, no wipe

    after = [(name, r.status_code, r.content) for name, r in _snapshot(srv)]
    assert len(after) == len(before)
    for (n1, s1, b1), (n2, s2, b2) in zip(before, after):
        assert n1 == n2 and (s1, b1) == (s2, b2), \
            "FR-20: read {!r} differs across restart: {!r} vs {!r}".format(n1, b1[:160], b2[:160])


def test_a16_step24_counter_continues_max_plus_1(srv):
    """Covers FR-14, FR-18, A-7, A-16, E7 — §Data steps 23–24: after the
    restart the next valid POST (step 24, a 100-öre kort sale later than
    step 17) is 201 with id 12 = max(existing)+1 (no id is reissued, FR-14(b));
    the drawer is unchanged by a kort row (saldo 10001) with antal_salu 8;
    then a refused POST (old ts) after the restart still consumes no id and
    the following valid POST takes 13 — the counter survives restart but is
    row-derived, never a phantom-ahead value."""
    replay(srv, through=22)
    srv.restart()

    ok = srv.sale(100, "kort", "2026-03-11T12:00:00")
    assert ok.status_code == 201, "FR-14(b): step 24 must be 201, got {} {!r}".format(
        ok.status_code, ok.text[:160])
    assert_kvitto_row(ok.json(), id=12, typ="försäljning", belopp_ore=100,
                      betalning="kort", ts="2026-03-11T12:00:00")
    body = srv.kassan().json()
    assert body == {"saldo_ore": 10001, "antal_salu": 8, "antal_retur": 4}, \
        "FR-18/A-7: after step 24 (a KORT sale) the drawer legs are pinned"
    assert_json_ints(body, "A-7: kassan after step 24")  # FIX-1 (FR-4/FR-18)

    srv.expect_error(srv.sale(5, "kort", "2026-03-11T11:00:00"), 409)  # old ts: check 5
    nxt = srv.sale(7, "swish", "2026-03-11T13:00:00")
    assert_kvitto_row(nxt.json(), id=13)  # the refused POST consumed no id
    ids = [row["id"] for row in srv.kvitton_json()]
    assert ids == list(range(1, 14)), "FR-14(a): id set stays exactly {{1..13}}, got {!r}".format(ids)


def test_fr14d_file_wipe_restarts_everything(srv):
    """Covers FR-2, FR-14, A-18, E7, Q6 — deleting the KASSAN_DB file while
    stopped (and any WAL sidecars) yields a factory-empty service on next
    start: list [], kassan zeros, dagsslut zeros AND the id counter restarts
    at 1 — the next id depends only on the row set, never on a dead counter
    (an implementation whose next id survives a DB-file wipe is wrong,
    FR-14(d)); a ts of 2020 is accepted with an empty ledger (check 5
    vacuous)."""
    replay(srv, through=17)  # 11 rows, last ts 2026-03-11T09:15:00
    srv.restart(wipe_db=True)

    assert srv.kvitton().json() == [], "FR-2: wiped DB must read factory-empty"
    assert srv.kassan().json() == {"saldo_ore": 0, "antal_salu": 0, "antal_retur": 0}
    assert_json_ints(srv.kassan().json(), "FR-14(d): drawer after file wipe")  # FIX-1
    assert srv.dagsslut("2026-03-10").json() == empty_report("2026-03-10")
    assert_json_ints(srv.dagsslut("2026-03-10").json(), "FR-14(d): report after file wipe")  # FIX-1

    ok = srv.sale(25050, "kort", "2020-01-01T00:00:00")
    assert ok.status_code == 201, "FR-14(d): fresh file must accept any valid ts"
    assert_kvitto_row(ok.json(), id=1, belopp_ore=25050, ts="2020-01-01T00:00:00")


def test_a18_reset_exact_json_and_indistinguishable(srv):
    """Covers FR-19, FR-14, FR-19, A-18, Q6 — POST /api/seed/reset answers
    200 with the EXACT JSON object {"ok": true} (parsed body == {"ok": True},
    key set exactly {"ok"}); afterwards: list [], kassan all-zero, dagsslut
    2026-03-10 zeros, the next valid POST is id 1 on any FR-6-valid ts
    (2020-01-01 — counter restarted AND check 5 vacuous again) — the reset
    state is API-indistinguishable from a never-used fresh database (Q6):
    the same read legs byte-match a factory boot."""
    replay(srv, through=22)
    before_reset_reads = [(n, r.status_code, r.content) for n, r in _snapshot(srv)]
    assert before_reset_reads[0][2] != b"[]", "test setup: ledger must be populated first"

    r = srv.reset()
    assert r.status_code == 200
    srv.expect_json_ct(r)
    body = r.json()
    assert body == {"ok": True} and set(body) == {"ok"}, \
        'FR-19: reset body must be exactly {{"ok": true}}, got {!r}'.format(body)

    assert srv.kvitton().json() == [], "FR-19: reset deletes every row"
    assert srv.kassan().json() == {"saldo_ore": 0, "antal_salu": 0, "antal_retur": 0}, \
        "FR-19: kassan all-zero after reset (FR-18 posture)"
    assert_json_ints(srv.kassan().json(), "A-18: drawer after reset")  # FIX-1
    assert srv.dagsslut("2026-03-10").json() == empty_report("2026-03-10"), \
        "FR-19: former busy day 2026-03-10 is zeros after reset"
    assert_json_ints(srv.dagsslut("2026-03-10").json(), "A-18: report after reset")  # FIX-1
    srv.expect_error(srv.kvitto(1), 404)  # old ids are gone

    # Q6 indistinguishability: the empty reset state must answer
    # byte-identically to a factory-fresh boot on a wiped file (same read
    # legs, raw bytes) — captured BEFORE any further POST touches it.
    reset_reads = [(name, r.status_code, r.content) for name, r in
                   (("list", srv.kvitton()), ("kassan", srv.kassan()),
                    ("dagsslut", srv.dagsslut("2020-01-01")))]

    ok = srv.sale(25050, "kort", "2020-01-01T00:00:00")
    assert ok.status_code == 201, "FR-14(c)/FR-19: post-reset valid ts must be accepted, got {} {!r}".format(
        ok.status_code, ok.text[:160])
    assert_kvitto_row(ok.json(), id=1, belopp_ore=25050, ts="2020-01-01T00:00:00")

    srv.restart(wipe_db=True)
    fresh_reads = [(name, r.status_code, r.content) for name, r in
                   (("list", srv.kvitton()), ("kassan", srv.kassan()),
                    ("dagsslut", srv.dagsslut("2020-01-01")))]
    for (n1, s1, b1), (n2, s2, b2) in zip(reset_reads, fresh_reads):
        assert (n1, s1, b1) == (n2, s2, b2), \
            "Q6: reset state {!r} is distinguishable from factory-empty: {!r} vs {!r}".format(
                n1, b1[:120], b2[:120])
