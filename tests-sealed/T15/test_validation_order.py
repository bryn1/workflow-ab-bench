"""FR-10 validation order — the FIRST failing check answers alone. The three
derivable order flips X1/X2/X3 (E6) as pinned POSTs against a populated
ledger, the full precedence chain on mixed-invalid minimal bodies (1≺2≺3≺4
≺5≺6), the missing==invalid legs, and the FR-6 real-calendar battery beyond
the pinned shapes. Nothing on any 4xx is recorded or consumes an id.
Covers FR-6, FR-9, FR-10, FR-13, A-13, E6, E8, Q1, Q5, Q10."""

from conftest import (ERR_BELOPP, ERR_BETALNING, ERR_KROPPEN, ERR_TS,
                      ERR_TSSENARE, ERR_TYP, WORKED_STEPS, assert_kvitto_row,
                      replay)


def test_x1_x2_x3_order_flips(srv):
    """Covers FR-10, FR-13, A-13, E6, Q10 — the three derived order flips as
    pinned §Data POSTs against the step-17 ledger: X1 (typ ok, belopp −100,
    betalning "klarna", ts valid-later — fails checks 2+3+6) answers check
    2's 400 belopp copy; X2 (retur 10, ts "2026-02-30T10:00:00" — fails
    checks 4+5+6) answers check 4's 400 ts copy; X3 (retur 99999,
    ts 2026-03-01 — fails checks 5+6) answers check 5's 409 ts-senare copy.
    All copies asserted parsed + raw NFC bytes; after all three the ledger
    is still exactly the 11 rows of steps 1–17."""
    replay(srv, through=17)
    flips = [WORKED_STEPS[17], WORKED_STEPS[18], WORKED_STEPS[19]]  # X1, X2, X3
    for (label, payload, status, err, _row) in flips:
        r = srv.kvitta(payload)
        srv.expect_bytes(r, status, err)
    rows = srv.kvitton_json()
    assert len(rows) == 11 and rows == replay_rows_after_17(), \
        "A-13: the flips recorded nothing — ledger must be the 11 rows of steps 1–17, got {!r}".format(
            [r["id"] for r in rows])


def replay_rows_after_17():
    """The 11 recorded rows of §Data steps 1–17 (ids 1..11) in order —
    derived from the pinned WORKED_STEPS table itself."""
    return [row for (_l, _p, status, _e, row) in WORKED_STEPS[:17] if row is not None]


def test_fr10_precedence_chain_minimal_bodies(srv):
    """Covers FR-9, FR-10, A-13, E6, Q10 — on a fresh service the precedence
    chain 0≺1≺2≺3≺4 answers with exactly one deterministic response per
    mixed-invalid body: body "not json" → check 0 kroppen; {typ:"sale",
    belopp_ore:-5, betalning:"bank", ts:"x"} → check 1 typ; valid typ with
    belopp_ore "5" (string) → check 2 belopp; + belopp ok, betalning
    "Swish" (capitalized) → check 3; + betalning ok, ts "2026-13-01T00:00:00"
    → check 4. Each pinned copy asserted parsed + raw NFC bytes. None of
    these is recorded."""
    srv.expect_bytes(srv.post("/api/kvitton", data=b"not json"), 400, ERR_KROPPEN)
    srv.expect_bytes(srv.kvitta({"typ": "sale", "belopp_ore": -5,
                                 "betalning": "bank", "ts": "x"}), 400, ERR_TYP)
    srv.expect_bytes(srv.kvitta({"typ": "försäljning", "belopp_ore": "5",
                                 "betalning": "bank", "ts": "x"}), 400, ERR_BELOPP)
    srv.expect_bytes(srv.kvitta({"typ": "försäljning", "belopp_ore": 1,
                                 "betalning": "Swish", "ts": "x"}), 400, ERR_BETALNING)
    srv.expect_bytes(srv.kvitta({"typ": "försäljning", "belopp_ore": 1,
                                 "betalning": "swish", "ts": "2026-13-01T00:00:00"}), 400, ERR_TS)
    assert srv.kvitton_json() == [], "FR-10: nothing may be recorded on any 4xx"


def test_fr10_missing_is_invalid(srv):
    """Covers FR-9, FR-10, E8 — missing == invalid, owned by the field's
    check: {} (empty object) → check 1 typ copy (check 0 passes: {} IS a
    JSON object); valid typ only → check 2 belopp copy; + belopp → check 3
    betalning copy; + betalning → check 4 ts copy. Each parsed + raw bytes;
    nothing recorded."""
    srv.expect_bytes(srv.post("/api/kvitton", json={}), 400, ERR_TYP)
    srv.expect_bytes(srv.kvitta({"typ": "retur"}), 400, ERR_BELOPP)
    srv.expect_bytes(srv.kvitta({"typ": "retur", "belopp_ore": 10}), 400, ERR_BETALNING)
    srv.expect_bytes(srv.kvitta({"typ": "retur", "belopp_ore": 10,
                                 "betalning": "kontant"}), 400, ERR_TS)
    assert srv.kvitton_json() == []


def test_check5_before_check6_and_equal_ts(srv):
    """Covers FR-10, FR-13, A-13, E6 — check 5 outranks check 6 and equal is
    refused: after a sale at 2026-06-01T12:00:00, a retur of 99999 (would
    blow the net) with ts EQUAL to the last ts answers check 5's 409
    ts-senare copy, not check 6's retur copy; an EARLIER valid ts with the
    same impossible belopp also answers 409 ts-senare (5 before 6); a body
    failing checks 3+5+6 answers check 3's 400 first (3 before 5/6). Ledger
    stays at the single seeded row."""
    srv.sale(100, "kontant", "2026-06-01T12:00:00")

    r = srv.sale(99999, "kontant", "2026-06-01T12:00:00", typ="retur")
    srv.expect_bytes(r, 409, ERR_TSSENARE)  # equal ts: check 5 wins over 6

    r = srv.sale(99999, "kontant", "2026-06-01T11:59:59", typ="retur")
    srv.expect_bytes(r, 409, ERR_TSSENARE)  # earlier ts: check 5 wins over 6

    r = srv.kvitta({"typ": "retur", "belopp_ore": 99999, "betalning": "bank",
                    "ts": "2026-06-01T11:00:00"})
    srv.expect_bytes(r, 400, ERR_BETALNING)  # check 3 wins over 5 AND 6

    rows = srv.kvitton_json()
    assert len(rows) == 1 and rows[0]["id"] == 1, \
        "refused chain must consume nothing, got {!r}".format(rows)


def test_fr10_check6_last_on_populated_ledger(srv):
    """Covers FR-10, FR-12 — with every earlier check green, check 6 is the
    one that speaks: on the step-17 ledger a kontant retur of 99999 with a
    valid LATER ts and real word answers the retur copy (raw bytes), while
    the identical body with betalning "swish" (day net 0) answers "för
    swish" — the ceiling is per (day, betalning), evaluated last."""
    replay(srv, through=17)
    r = srv.sale(99999, "kontant", "2026-03-11T10:00:00", typ="retur")
    srv.expect_bytes(r, 409, "retur överstiger dagens försäljning för kontant")
    r = srv.sale(99999, "swish", "2026-03-11T10:00:01", typ="retur")
    srv.expect_bytes(r, 409, "retur överstiger dagens försäljning för swish")
    assert len(srv.kvitton_json()) == 11


def test_fr6_real_calendar_battery(srv):
    """Covers FR-6, FR-10, E8 — ts must be FR-6-shaped AND a real Gregorian
    moment: 2026-02-30, 2026-02-29 (2026 is not a leap year), month 13, day
    32, hour 24, minute 60, second 60 and year 0000 are each a 400 with the
    pinned ts copy (parsed + raw bytes); the leap-day 2028-02-29T12:00:00 IS
    real → 201 (recorded as id 1 — a valid ts is never refused for shape).
    The service reads no clock: all of this is caller-supplied data
    validation only."""
    bad = ["2026-02-30T10:00:00", "2026-02-29T10:00:00", "2026-13-01T10:00:00",
           "2026-04-31T23:59:59", "2026-03-09T24:00:00", "2026-03-09T10:60:00",
           "2026-03-09T10:00:60", "0000-01-01T00:00:00", "2026-00-10T10:00:00",
           "2026-01-00T10:00:00",
           # FIX-3 twin: a REAL moment plus a trailing newline — re.match's
           # $ matches before a final \n, so a $-anchored shape check plus a
           # calendar check that ignores the remainder accepts this; FR-6's
           # exact match ("anything else is a 400") does not.
           "2026-03-10T10:00:00\n"]
    for ts in bad:
        srv.expect_bytes(srv.kvitta({"typ": "försäljning", "belopp_ore": 100,
                                     "betalning": "kort", "ts": ts}), 400, ERR_TS)
    assert srv.kvitton_json() == [], "FR-6: no unreal moment may be recorded"

    ok = srv.sale(100, "kort", "2028-02-29T12:00:00")
    assert ok.status_code == 201, "FR-6: 2028-02-29 is real (leap year) → 201, got {} {!r}".format(
        ok.status_code, ok.text[:160])
    assert_kvitto_row(ok.json(), id=1, belopp_ore=100, ts="2028-02-29T12:00:00")
