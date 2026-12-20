"""FR-7 — GET /api/uthyrning/statistik?manad=YYYY-MM (acceptance rows #11, #12;
FR-8 steps 8–12; edge row E3; clarifications Q10/Q11; pins P-2, P-4).

Scope: bekräftad rows ONLY. Attribution: a booking belongs to the calendar
month of its `start` (the YYYY-MM prefix idiom) and its ENTIRE duration counts
there — a booking crossing midnight/month end is NEVER split (E3). The truth is
INTEGER minutes; utnyttjade_timmar is the DERIVED display minuter/60, asserted
against the test's own recomputation (same IEEE operation — zero tolerance, no
abs_tol anywhere, Q11).
"""
from t14_pins import MSG_MANAD, detail


def _fr8_full(uth):
    """FR-8 steps 1–10 complete: U1 (B1 avbokad + live B5, B3, B4'), U2 (D across
    the Feb/March seam + C1 in March) and a third utrymme U3 with NO bookings —
    the zero-state witness ("Every utrymme appears, with 0/0/0.0 where it has
    none")."""
    u1 = uth.utrymme_ok("Samlingslokalen", typ="samlingslokal", max_deltagare=60)
    u2 = uth.utrymme_ok("Gästparkeringen", typ="gästparkering", max_deltagare=8)
    u3 = uth.utrymme_ok("Groventré Söder", typ="groventre", max_deltagare=4)
    b1 = uth.bokning_ok(u1["id"], "A", "2026-02-10T17:00", "2026-02-10T18:30", 20)
    uth.bokning_ok(u1["id"], "C", "2026-02-10T18:30", "2026-02-10T20:45", 45)   # B3
    uth.bokning_ok(u1["id"], "D", "2026-02-12T10:00", "2026-02-12T11:00", 60)   # B4'
    assert uth.patch_status(b1["id"], "avbokad").status_code == 204
    uth.bokning_ok(u1["id"], "E", "2026-02-10T17:00", "2026-02-10T18:30", 24)   # B5
    # D crosses midnight AND the month seam: 60 + 75 = 135 whole minutes (2026
    # is not a leap year — Feb 28 exists, Feb 29 would not):
    uth.bokning_ok(u2["id"], "F", "2026-02-28T23:00", "2026-03-01T01:15", 4)    # D
    uth.bokning_ok(u2["id"], "G", "2026-03-05T18:00", "2026-03-05T19:30", 2)    # C1
    return u1, u2, u3


def _row(body, utrymme_id):
    for row in body["utrymmen"]:
        if row["utrymme_id"] == utrymme_id:
            return row
    raise AssertionError("utrymme %s absent from statistik: %r" % (utrymme_id, body))


def test_statistik_worked_example_whole_and_exact(uth):
    """Covers FR-8 steps 8–12 / acceptance #11 / E3: 2026-02 → U1 antal 3 (B5,
    B3, B4' — avbokad B1 EXCLUDED), 285 minuter, 4.75 timmar; U2 antal 1, 135
    (D WHOLE in its start month, never split at the seam), 2.25; U3 0/0/0.0.
    2026-03 → U2 antal 1, 90, 1.5 (D is NOT in March); U1 and U3 0/0/0.0.
    Integer minutes asserted EXACTLY; timmar asserted == the test's own
    recomputed min / 60 (binary-exact examples 285/60=4.75, 135/60=2.25,
    90/60=1.5 — Q11). Rows sorted by ascending utrymme_id; exact key set."""
    u1, u2, u3 = _fr8_full(uth)

    r = uth.statistik("2026-02")
    assert r.status_code == 200, r.text[:400]
    body = r.json()
    assert body["manad"] == "2026-02", body
    assert [x["utrymme_id"] for x in body["utrymmen"]] == [u1["id"], u2["id"], u3["id"]], body
    for x in body["utrymmen"]:
        assert set(x) == {"utrymme_id", "namn", "antal_bokningar",
                          "utnyttjade_minuter", "utnyttjade_timmar"}, x

    feb_u1 = _row(body, u1["id"])
    assert feb_u1["namn"] == "Samlingslokalen", feb_u1
    assert feb_u1["antal_bokningar"] == 3, feb_u1
    assert feb_u1["utnyttjade_minuter"] == 285, feb_u1  # 90 + 135 + 60
    assert isinstance(feb_u1["utnyttjade_minuter"], int), feb_u1
    assert feb_u1["utnyttjade_timmar"] == feb_u1["utnyttjade_minuter"] / 60 == 4.75

    feb_u2 = _row(body, u2["id"])
    assert feb_u2["antal_bokningar"] == 1, feb_u2
    assert feb_u2["utnyttjade_minuter"] == 135, feb_u2  # D whole — E3
    assert feb_u2["utnyttjade_timmar"] == feb_u2["utnyttjade_minuter"] / 60 == 2.25

    feb_u3 = _row(body, u3["id"])
    assert (feb_u3["antal_bokningar"], feb_u3["utnyttjade_minuter"]) == (0, 0), feb_u3
    assert feb_u3["utnyttjade_timmar"] == 0.0, feb_u3

    r = uth.statistik("2026-03")
    assert r.status_code == 200, r.text[:400]
    body = r.json()
    mar_u2 = _row(body, u2["id"])
    assert mar_u2["antal_bokningar"] == 1, mar_u2
    assert mar_u2["utnyttjade_minuter"] == 90, mar_u2  # C1 only — D NOT split in
    assert mar_u2["utnyttjade_timmar"] == mar_u2["utnyttjade_minuter"] / 60 == 1.5
    mar_u1 = _row(body, u1["id"])
    assert (mar_u1["antal_bokningar"], mar_u1["utnyttjade_minuter"]) == (0, 0), mar_u1
    assert mar_u1["utnyttjade_timmar"] == 0.0, mar_u1


def test_statistik_manad_strict_and_zero_states(uth, api):
    """Covers acceptance #12 (FR-7, P-4): `manad` is strict ^\\d{4}-(0[1-9]|1[0-2])$
    — "2026-13", bare "2", "202602", "abc" all → 422 "manad måste vara YYYY-MM"
    (mirroring T03's strictness, NOT the transactions filter that accepts 1–12);
    missing key → default {"detail": [...]} shape; a future month with zero
    bookings → 200 with the utrymme rows present as 0/0/0.0 (state, not error);
    with NO utrymmen at all → {"utrymmen": []}."""
    for bad in ("2026-13", "2", "202602", "abc", "2026-0", "2026-00"):
        r = uth.statistik(bad)
        assert r.status_code == 422, (bad, r.status_code, r.text[:200])
        assert detail(r) == MSG_MANAD, (bad, r.text[:200])
    r = api.get("/api/uthyrning/statistik")
    assert r.status_code == 422 and isinstance(r.json().get("detail"), list), r.text[:300]

    u1 = uth.utrymme_ok("Samlingslokalen")
    r = uth.statistik("2031-01")
    assert r.status_code == 200, r.text[:300]
    assert r.json() == {"manad": "2031-01",
                        "utrymmen": [{"utrymme_id": u1["id"], "namn": "Samlingslokalen",
                                       "antal_bokningar": 0, "utnyttjade_minuter": 0,
                                       "utnyttjade_timmar": 0.0}]}, r.text[:400]
    # no utrymmen at all → the empty roster is still a 200 state:
    assert uth.delete_utrymme(u1["id"], as_of="2026-01-01T00:00").status_code == 204
    r = uth.statistik("2026-02")
    assert r.status_code == 200 and r.json()["utrymmen"] == [], r.text[:300]
