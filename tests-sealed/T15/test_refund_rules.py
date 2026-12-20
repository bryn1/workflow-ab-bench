"""The FR-12 refund ladder in isolation: the 4575/4576 equality-plus-one
boundary with the byte-pinned NFC flagship copy (A-9/E2), running net vs
gross day sales (A-10/E3), per-payment-type isolation with the payment word
verbatim in the copy (A-11/E4), the closed-day cross-day refusal (A-12/E5)
and the half-open day window on both the report and the refund rule
(A-8/E1). Fresh minimal ledgers per leg so each boundary is unambiguous.
Covers FR-5, FR-11, FR-12, FR-17, A-8, A-9, A-10, A-11, A-12, E1, E2, E3,
E4, E5, Q2, Q3, Q4, Q7."""

from conftest import (ERR_RETUR_KONTANT, ERR_RETUR_KORT, assert_json_ints,
                      empty_report, ERR_RETUR_KONTANT_UTF8, NFD_MARKER)


def test_e2_ladder_4575_4576_and_net_zero(srv):
    """Covers FR-12, FR-10, A-9, A-10, E2, E3, Q3, Q7 — one kontant sale of
    4575 öre on 2026-06-01: a retur of 4576 (net+1) is 409 carrying the
    byte-pinned flagship — asserted on RAW wire BYTES (b"retur \\xc3\\xb6ver...
    kontant" contained; parsed equal to the NFC literal; no NFD CC 88
    sequence); retur 4575 (b == net) is 201 and takes the net to exactly 0;
    then retur 1 is 409 again although GROSS day sales are 4575 — the rule
    reads the RUNNING NET, not the gross (E3). Refused legs record nothing:
    the ledger is 2 rows at the end and the refused POSTs consumed no id."""
    srv.sale(4575, "kontant", "2026-06-01T09:00:00")

    refused = srv.sale(4576, "kontant", "2026-06-01T09:01:00", typ="retur")
    srv.expect_bytes(refused, 409, ERR_RETUR_KONTANT)  # flagship: parsed + raw bytes
    assert ERR_RETUR_KONTANT_UTF8 in refused.content, \
        "A-9/E10: raw body must contain the flagship UTF-8 bytes, got {!r}".format(refused.content[:300])
    assert NFD_MARKER not in refused.content, \
        "Q7: flagship response must carry composed NFC bytes only, got {!r}".format(refused.content[:300])
    assert len(srv.kvitton_json()) == 1, "FR-12: a refused retur records nothing"

    ok = srv.sale(4575, "kontant", "2026-06-01T09:02:00", typ="retur")
    assert ok.status_code == 201, "FR-12: b == net (4575) is LEGAL, got {} {!r}".format(
        ok.status_code, ok.text[:200])
    assert srv.kvitton_json()[1] == {"id": 2, "typ": "retur", "belopp_ore": 4575,
                                     "betalning": "kontant", "ts": "2026-06-01T09:02:00"}

    zero_net = srv.sale(1, "kontant", "2026-06-01T09:03:00", typ="retur")
    srv.expect_bytes(zero_net, 409, ERR_RETUR_KONTANT)  # net is 0, gross 4575 — E3
    rows = srv.kvitton_json()
    assert len(rows) == 2 and [r["id"] for r in rows] == [1, 2], \
        "A-16/E7: both refusals consumed no id, ids stay exactly {{1,2}}, got {!r}".format(
            [r["id"] for r in rows])


def test_e2_kort_ladder_5000_3001_3000(srv):
    """Covers FR-12, FR-10, A-9, E2 — the same ladder on kort with the
    worked example's numbers: sale 5000; retur 2000 → 201 (net 3000); retur
    3001 (net+1) → 409 with the pinned copy carrying the REQUEST's payment
    word verbatim ("... för kort", raw bytes asserted); retur 3000 (== net)
    → 201, net exactly 0; retur 1 → 409. Ledger afterwards: exactly the 4
    recorded rows, ids {1..4}."""
    srv.sale(5000, "kort", "2026-06-01T10:00:00")
    ok = srv.sale(2000, "kort", "2026-06-01T10:01:00", typ="retur")
    assert ok.status_code == 201, "FR-12: 2000 <= net 5000 must be 201, got {}".format(ok.status_code)

    over = srv.sale(3001, "kort", "2026-06-01T10:02:00", typ="retur")
    srv.expect_bytes(over, 409, ERR_RETUR_KORT)  # payment word verbatim, NFC bytes

    srv.sale(3000, "kort", "2026-06-01T10:03:00", typ="retur")  # == net → legal
    one = srv.sale(1, "kort", "2026-06-01T10:04:00", typ="retur")
    srv.expect_bytes(one, 409, ERR_RETUR_KORT)

    ids = [r["id"] for r in srv.kvitton_json()]
    assert ids == [1, 2, 3], "refused legs consume no id, got {!r}".format(ids)


def test_e4_payment_type_isolation(srv):
    """Covers FR-12, FR-10, A-11, E4 — refunds are keyed on (date,
    betalning): with the day holding 4575 öre of kontant takings, a 1-öre
    kort retur is 409 with "... för kort" (kontant takings never cover a
    kort refund); after a 5000-öre kort sale the 1-öre retur becomes 201;
    and a 1-öre swish retur is 409 with "... för swish" although the day now
    holds both kontant and kort takings. The refusal copy always carries the
    REQUEST's payment word verbatim (raw bytes, NFC)."""
    srv.sale(4575, "kontant", "2026-06-01T09:00:00")

    r = srv.sale(1, "kort", "2026-06-01T09:01:00", typ="retur")
    srv.expect_bytes(r, 409, ERR_RETUR_KORT)

    srv.sale(5000, "kort", "2026-06-01T09:02:00")
    ok = srv.sale(1, "kort", "2026-06-01T09:03:00", typ="retur")
    assert ok.status_code == 201, "E4: after a kort sale the same retur must be 201, got {}".format(
        ok.status_code)

    sw = srv.sale(1, "swish", "2026-06-01T09:04:00", typ="retur")
    assert sw.status_code == 409, "E4: day takings of OTHER types never cover a swish retur"
    err = srv.expect_error(sw, 409)
    expected = "retur överstiger dagens försäljning för swish"
    assert err == expected, "FR-10: copy must carry the request word verbatim, got {!r}".format(err)
    assert b"retur \xc3\xb6verstiger dagens f\xc3\xb6rs\xc3\xa4ljning f\xc3\xb6r swish" in sw.content, \
        "E10: swish-variant raw NFC bytes expected, got {!r}".format(sw.content[:300])
    assert NFD_MARKER not in sw.content


def test_e5_cross_day_never_reopens(srv):
    """Covers FR-11, FR-12, A-12, E5, Q4 — a closed day never reopens: with
    500 öre of unrefunded kontant takings on 2026-06-01, a 1-öre kontant
    retur dated 2026-06-02 is 409 (the rule reads the RETUR's own day, never
    the sale's); once 06-02 has its OWN 2-öre kontant takings, a 1-öre retur
    dated 06-02 becomes 201. Day 06-01's report stays untouched at 500
    throughout (a reported day's numbers never move retroactively)."""
    srv.sale(500, "kontant", "2026-06-01T10:00:00")

    r = srv.sale(1, "kontant", "2026-06-02T08:00:00", typ="retur")
    srv.expect_bytes(r, 409, ERR_RETUR_KONTANT)  # E5: 06-02 net is 0

    srv.sale(2, "kontant", "2026-06-02T09:00:00")
    ok = srv.sale(1, "kontant", "2026-06-02T09:01:00", typ="retur")
    assert ok.status_code == 201, "E5/Q4: today's own takings enable today's retur"

    d1 = srv.dagsslut("2026-06-01").json()
    assert d1["salu"]["kontant"] == 500 and d1["retur"]["kontant"] == 0 and \
        d1["netto"]["kontant"] == 500, \
        "Q4: day 06-01 must not move retroactively, got {!r}".format(d1)
    assert_json_ints(d1, "E5: day 06-01 report")  # FIX-1 (FR-4/FR-17)
    d2 = srv.dagsslut("2026-06-02").json()
    assert d2["salu"]["kontant"] == 2 and d2["retur"]["kontant"] == 1 and \
        d2["netto"]["kontant"] == 1, \
        "FR-17: day 06-02 per-type sums, got {!r}".format(d2)
    assert_json_ints(d2, "E5: day 06-02 report")  # FIX-1 (FR-4/FR-17)


def test_e1_half_open_day_window(srv):
    """Covers FR-11, FR-17, FR-12, A-8, E1, Q2 — the day of a transaction is
    the half-open [D 00:00:00, D+1 00:00:00): a sale at 2026-03-09T23:59:59
    (1000 öre) stays in 03-09; the midnight sale 2026-03-10T00:00:00 (4575
    öre) is 03-10's FIRST row; 2026-03-10T23:59:59 (1 öre) is 03-10's last;
    reports: 03-09 kontant 1000, 03-10 kontant 4576 (both probes inside),
    03-11 all zeros. The refund rule uses the SAME window: a 1-öre kontant
    retur at exactly 2026-03-11T00:00:00 is 409 — the 1-öre sale one second
    earlier belongs to 03-10's net, not 03-11's."""
    srv.sale(1000, "kontant", "2026-03-09T23:59:59")
    srv.sale(4575, "kontant", "2026-03-10T00:00:00")
    srv.sale(1, "kontant", "2026-03-10T23:59:59")

    d09 = srv.dagsslut("2026-03-09").json()
    assert d09["salu"] == {"kort": 0, "swish": 0, "kontant": 1000} and \
        d09["antal"] == {"salu": 1, "retur": 0} and d09["kassa_rorelse"] == 1000, \
        "E1: 23:59:59 stays in its own day, got {!r}".format(d09)
    assert_json_ints(d09, "E1: day 03-09 report")  # FIX-1 (FR-4/FR-17)
    d10 = srv.dagsslut("2026-03-10").json()
    assert d10["salu"] == {"kort": 0, "swish": 0, "kontant": 4576} and \
        d10["antal"] == {"salu": 2, "retur": 0} and d10["kassa_rorelse"] == 4576, \
        "E1/Q2: midnight belongs to the NEW day and both probes sit inside 03-10, got {!r}".format(d10)
    assert_json_ints(d10, "E1: day 03-10 report")  # FIX-1 (FR-4/FR-17)
    d11 = srv.dagsslut("2026-03-11").json()
    assert d11 == empty_report("2026-03-11"), \
        "E1: 03-11 must still be an empty day"
    assert_json_ints(d11, "E1: empty day 03-11 report")  # FIX-1 (FR-4/FR-17)

    r = srv.sale(1, "kontant", "2026-03-11T00:00:00", typ="retur")
    srv.expect_bytes(r, 409, ERR_RETUR_KONTANT)  # Q2: same half-open window on the net rule
