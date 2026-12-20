"""FR-6 — GET /api/uthyrning?fran=&till= calendar (acceptance row #13; FR-8
steps 13–14; edge row E6; pins P-3, P-7).

ONE overlap mechanism, two uses: a bekräftad booking appears iff
[start, slut) overlaps the query window [fran, till) by the SAME half-open
rule as the conflict rule (start < till AND fran < slut). Ending exactly at
fran and starting exactly at till are EXCLUDED; starting exactly at fran or
ending exactly at till are INCLUDED. fran == till is the legal empty window.
"""
from t14_pins import (MSG_FRAN_TILL, detail, items, msg_fran_fmt, msg_till_fmt)


def _fr8_rows(uth):
    """FR-8 steps 1–7 rows: B1 (avbokad), B3, B4' on U1 and the re-booked B5 —
    exactly the state step 13/14 probe. Returns (B5, B3, B4')."""
    u1 = uth.utrymme_ok("Samlingslokalen", typ="samlingslokal", max_deltagare=60)
    b1 = uth.bokning_ok(u1["id"], "A", "2026-02-10T17:00", "2026-02-10T18:30", 20)
    b3 = uth.bokning_ok(u1["id"], "C", "2026-02-10T18:30", "2026-02-10T20:45", 45)
    b4 = uth.bokning_ok(u1["id"], "D", "2026-02-12T10:00", "2026-02-12T11:00", 60)
    assert uth.patch_status(b1["id"], "avbokad").status_code == 204
    b5 = uth.bokning_ok(u1["id"], "E", "2026-02-10T17:00", "2026-02-10T18:30", 24)
    return b5, b3, b4


def test_calendar_window_lists_confirmed_in_api_order(uth):
    """Covers FR-8 step 13 (acceptance #13): the 02-10 window returns [B5, B3]
    in THAT order — (start, id) ascending, 17:00 < 18:30; the API sorts, the UI
    never re-sorts; rows keyed EXACTLY like FR-4's list (seven keys, no extras);
    avbokad B1 absent; B4' (02-12) outside the window."""
    b5, b3, b4 = _fr8_rows(uth)
    r = uth.calendar("2026-02-10T00:00", "2026-02-11T00:00")
    assert r.status_code == 200, r.text[:300]
    rows = items(r)
    assert [row["id"] for row in rows] == [b5["id"], b3["id"]], rows
    for row in rows:
        assert set(row) == {"id", "utrymme_id", "kontaktperson", "start", "slut",
                            "deltagare", "status"}, row
        assert row["status"] == "bekräftad", row


def test_calendar_window_seams_exactly_on_the_boundaries(uth):
    """Covers FR-8 step 14 / E6 (acceptance #13): fran=18:30 till=02-12T10:00 →
    ONLY B3: B5 slut 18:30 == fran → fran < slut FALSE → excluded; B4' start
    == till → start < till FALSE → excluded. The inclusive sides: a window
    STARTING exactly at B3's start includes it; a window ENDING exactly at
    B4'.slut includes B4'."""
    b5, b3, b4 = _fr8_rows(uth)
    r = uth.calendar("2026-02-10T18:30", "2026-02-12T10:00")
    assert r.status_code == 200, r.text[:300]
    assert [row["id"] for row in items(r)] == [b3["id"]], r.text[:400]
    # start == fran is INSIDE the half-open window:
    r = uth.calendar("2026-02-10T18:30", "2026-02-10T19:00")
    assert [row["id"] for row in items(r)] == [b3["id"]], r.text[:400]
    # slut == till is INSIDE: B4' 10:00–11:00 vs window ending exactly 11:00:
    r = uth.calendar("2026-02-12T09:00", "2026-02-12T11:00")
    assert [row["id"] for row in items(r)] == [b4["id"]], r.text[:400]


def test_calendar_fran_storre_an_till_byte_identical_to_granskning(uth, api):
    """Covers acceptance #13 (P-3): the fran>till rejection message is the
    granskning message VERBATIM — asserted by fetching BOTH live and comparing
    the detail strings byte-for-byte (not just against a mirror constant)."""
    ref = api.get("/api/granskning", params={"fran": 2024, "till": 2023})
    assert ref.status_code == 422, (ref.status_code, ref.text[:200])
    got = uth.calendar("2026-02-11T00:00", "2026-02-10T00:00")
    assert got.status_code == 422, (got.status_code, got.text[:200])
    assert detail(got) == detail(ref) == MSG_FRAN_TILL, (got.text[:200], ref.text[:200])
    # fran == till is the legal EMPTY window (Q3: a legitimate question):
    same = uth.calendar("2026-02-11T00:00", "2026-02-11T00:00")
    assert same.status_code == 200 and items(same) == [], same.text[:300]


def test_calendar_malformed_and_missing_params(uth):
    """Covers acceptance #13 tail (FR-6): malformed fran/till hit the FR-4
    datetime message per field (bad time 25:00 chosen so the malformed check,
    not the order check, is unambiguous); missing BOTH params → the FastAPI
    default {"detail": [...]} 422 (both required)."""
    r = uth.calendar("2026-02-09T25:00", "2026-02-10T00:00")
    assert r.status_code == 422 and detail(r) == msg_fran_fmt(), r.text[:300]
    r = uth.calendar("2026-02-09T00:00", "2026-02-10T00:00:00")
    assert r.status_code == 422 and detail(r) == msg_till_fmt(), r.text[:300]
    r = uth.api.get("/api/uthyrning")
    assert r.status_code == 422 and isinstance(r.json().get("detail"), list), r.text[:300]
