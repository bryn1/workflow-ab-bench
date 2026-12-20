"""GET /api/dagsslut — the pinned per-type reconciliation reports of the
worked example (A-4/A-5/A-6), the day-attribution arithmetic they freeze
(A-8/E1), and the FR-16 datum parameter contract (A-19). Reports are
compared as fully parsed JSON against the spec's byte-comparable literals:
exact key set, exact ints, echoed datum. Covers FR-11, FR-16, FR-17, A-4,
A-5, A-6, A-8, A-19, E1, E9."""

from conftest import (REPORT_0309, REPORT_0310, REPORT_0311, assert_json_ints,
                      empty_report, replay)


def test_a4_dagsslut_2026_03_09(srv):
    """Covers FR-11, FR-17, A-4, A-8 — after §Data step 22 the 03-09 report
    is exactly {antal 3/0, salu kort 25050 / swish 999 / kontant 10000,
    retur all 0, netto = salu, summa_salu 36049, summa_netto 36049,
    kassa_rorelse 10000}: the midnight row step 4 (4575 öre) is NOT here —
    summa_salu 36049 proves the new day already owned it (E1)."""
    replay(srv, through=22)
    r = srv.dagsslut("2026-03-09")
    assert r.status_code == 200
    srv.expect_json_ct(r)
    assert r.json() == REPORT_0309, \
        "A-4: dagsslut 2026-03-09 must equal the pinned report, got {!r}".format(r.json())
    assert_json_ints(r.json(), "A-4: dagsslut 2026-03-09")  # FIX-1 (FR-4/FR-17)


def test_a5_dagsslut_2026_03_10(srv):
    """Covers FR-11, FR-12, FR-17, A-5, A-8 — after step 22 the 03-10 report
    is exactly {antal 3/3, salu kort 5000 / swish 0 / kontant 4576, retur
    kort 5000 / swish 0 / kontant 4575, netto kort 0 / swish 0 / kontant 1,
    summa 9576/9575/1, kassa_rorelse 1}: the midnight row 4575 (step 4) and
    the 23:59:59 row 1 öre (step 13) are INSIDE 03-10 — the half-open day
    [00:00:00, +1 00:00:00) owns both endpoints of the probe pair (E1)."""
    replay(srv, through=22)
    r = srv.dagsslut("2026-03-10")
    assert r.status_code == 200
    srv.expect_json_ct(r)
    assert r.json() == REPORT_0310, \
        "A-5: dagsslut 2026-03-10 must equal the pinned report, got {!r}".format(r.json())
    assert_json_ints(r.json(), "A-5: dagsslut 2026-03-10")  # FIX-1 (FR-4/FR-17)


def test_a6_dagsslut_2026_03_11_and_empty_days(srv):
    """Covers FR-11, FR-17, A-6, E9 — after step 22: the 03-11 report is
    exactly {antal 1/1, salu kontant 500, retur kontant 500, netto all 0,
    summa 500/500/0, kassa_rorelse 0} (steps 14/16 refused so nothing else
    landed on 03-11); an empty valid day (2026-03-12) and a far-future and a
    far-past valid day are 200 all-zeros with datum echoed — an empty day is
    a state, not an error (Q8)."""
    replay(srv, through=22)
    r = srv.dagsslut("2026-03-11")
    assert r.status_code == 200
    srv.expect_json_ct(r)
    assert r.json() == REPORT_0311, \
        "A-6: dagsslut 2026-03-11 must equal the pinned report, got {!r}".format(r.json())
    assert_json_ints(r.json(), "A-6: dagsslut 2026-03-11")  # FIX-1 (FR-4/FR-17)

    for datum in ("2026-03-12", "2026-03-08", "2099-12-31", "1999-01-01"):
        e = srv.dagsslut(datum)
        assert e.status_code == 200 and e.json() == empty_report(datum), \
            "FR-17/A-6: empty day {} must be 200 all-zeros with datum echoed, got {} {!r}".format(
                datum, e.status_code, e.text[:160])
        assert_json_ints(e.json(), "A-6: empty day {}".format(datum))  # FIX-1


def test_a19_dagsslut_param_contract(srv):
    """Covers FR-3, FR-16, A-19, E9 — datum is REQUIRED and must be both
    regex-shaped AND a real calendar day: missing, 2026-13-01, 2026-2-3 and
    the unreal 2026-02-30 each answer 400 with the ONE pinned NFC message
    (malformed and unreal share it) asserted parsed + raw bytes; the leap
    date 2028-02-29 is real → 200 zeros; extra query parameters are ignored;
    GET /api/dagsslut/ (trailing slash) is a route miss → 404."""
    from conftest import ERR_DATUM

    srv.expect_bytes(srv.dagsslut(), 400, ERR_DATUM)  # missing datum
    for bad in ("2026-13-01", "2026-2-3", "2026-02-30", "2026-00-10",
                "2026-01-32", "20260310", "2026-03-10T00:00:00", "",
                # FIX-3 twins: re.match's $ matches before a final newline,
                # so a $-anchored datum check (optionally with a calendar
                # check on the captured groups) accepts "2026-03-10\n";
                # FR-16's exact regex match does not. Padding is the same
                # class: neither the leading- nor the trailing-padded value
                # matches the pinned shape.
                "2026-03-10\n", " 2026-03-10", "2026-03-10 "):
        srv.expect_bytes(srv.dagsslut(bad), 400, ERR_DATUM)

    leap = srv.dagsslut("2028-02-29")
    assert leap.status_code == 200 and leap.json() == empty_report("2028-02-29"), \
        "FR-16: 2028-02-29 is a real day (leap year) → 200 zeros, got {} {!r}".format(
            leap.status_code, leap.text[:160])
    assert_json_ints(leap.json(), "A-19: leap-day zeros report")  # FIX-1

    extra = srv.dagsslut("2026-03-10", extra_param="ignored", other=5)
    assert extra.status_code == 200 and extra.json() == empty_report("2026-03-10"), \
        "FR-16: extra query parameters must be ignored, got {} {!r}".format(
            extra.status_code, extra.text[:160])
    assert_json_ints(extra.json(), "A-19: extra-params report")  # FIX-1

    srv.expect_error(srv.get("/api/dagsslut/"), 404)  # trailing slash: route miss (FR-3)
