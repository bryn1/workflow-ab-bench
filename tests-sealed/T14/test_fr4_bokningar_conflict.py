"""FR-4 — bokningar: the pinned conflict rule, validation order 1..10, datetime
strictness, capacity BEFORE conflict (spec acceptance rows #4, #5, #6, #7, #8;
edge rows E1, E4, E5; the FR-8 worked-example steps 1–5).

THE conflict rule (pinned): the new booking is [start, slut), HALF-OPEN;
REJECT 409 iff some SAME-utrymme bekräftad row [start', slut') satisfies
start' < slut AND start < slut'. Adjacency (previous.slut == next.start) is
legal; avbokad rows are invisible; the response names the SMALLEST-id colliding
row with its raw stored strings joined by a plain hyphen-minus (U+002D).
"""
from t14_pins import (MSG_BACKWARDS, MSG_DELTARE_HELTAL, MSG_DELTARE_POS,
                      MSG_EMPTY_INTERVAL, MSG_KONTAKTPERSON_EMPTY, MSG_NAMN_EMPTY,
                      MSG_UTRYMME_404, MSG_UTRYMME_ID_HELTAL, detail, items,
                      msg_capacity, msg_krock, msg_slut_fmt, msg_start_fmt)

SETUP = {"namn": "Samlingslokalen", "typ": "samlingslokal", "max_deltagare": 60}


def _u1(uth):
    """FR-8 setup: U1 Samlingslokalen max 60 → id 1 on a fresh seed."""
    return uth.utrymme_ok("Samlingslokalen", typ="samlingslokal", max_deltagare=60)


# --- acceptance #4 / FR-8 steps 1–2: overlap is 409 with the exact string ----

def test_overlap_409_exact_pinned_string(uth):
    """Covers FR-8 steps 1–2 (acceptance #4): B1 17:00→18:30 → 201 bekräftad;
    B2 18:00→19:00 overlaps → 409 with the EXACT pinned string including
    "(2026-02-10T17:00-2026-02-10T18:30)" (hyphen-minus, not EM DASH)."""
    u1 = _u1(uth)
    b1 = uth.bokning_ok(u1["id"], "Anna Lindqvist", "2026-02-10T17:00",
                        "2026-02-10T18:30", 20)
    assert b1["status"] == "bekräftad", b1
    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "Erik",
                          "start": "2026-02-10T18:00", "slut": "2026-02-10T19:00",
                          "deltagare": 5})
    assert r.status_code == 409, (r.status_code, r.text[:300])
    assert detail(r) == msg_krock("Samlingslokalen", "2026-02-10T17:00",
                                  "2026-02-10T18:30"), r.text[:300]
    # the rejected booking stored NOTHING:
    assert [b["id"] for b in items(uth.bokningar())] == [b1["id"]], uth.bokningar().text[:300]


# --- acceptance #4 / FR-8 step 3 / E1: the adjacency seam is 201 -------------

def test_adjacency_slut_equals_start_is_201(uth):
    """Covers FR-8 step 3 / E1 (acceptance #4; clarifications Q8): B1 ends
    18:30, B3 starts 18:30 → start' < slut fails (18:30 < 18:30 is FALSE) →
    adjacency is legal → 201. A closed-interval implementation answers 409 here
    — this leg is the sealed witness of the half-open rule."""
    u1 = _u1(uth)
    uth.bokning_ok(u1["id"], "Anna", "2026-02-10T17:00", "2026-02-10T18:30", 20)
    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "Maria",
                          "start": "2026-02-10T18:30", "slut": "2026-02-10T20:45",
                          "deltagare": 45})
    assert r.status_code == 201, (r.status_code, r.text[:300])
    assert r.json()["status"] == "bekräftad", r.text[:300]


# --- FR-4: several overlapping rows → the SMALLEST-id one is named -----------

def test_conflict_names_smallest_id_and_list_sorts_by_start_id(uth):
    """Covers FR-4 (10) + FR-4 list contract: with B1 (id smallest, 17:00–18:30)
    and B3 (adjacent, 18:30–20:45) both overlapping a straddling attempt
    16:00→21:00, the 409 names the SMALLER id's raw strings. GET /bokningar
    lists ALL rows sorted by (start, id) ascending with EXACTLY the seven
    pinned bokning keys (the API sorts; avbokad included)."""
    u1 = _u1(uth)
    b1 = uth.bokning_ok(u1["id"], "A", "2026-02-10T17:00", "2026-02-10T18:30", 20)
    b3 = uth.bokning_ok(u1["id"], "C", "2026-02-10T18:30", "2026-02-10T20:45", 45)
    assert b1["id"] < b3["id"], (b1, b3)
    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "X",
                          "start": "2026-02-10T16:00", "slut": "2026-02-10T21:00",
                          "deltagare": 10})
    assert r.status_code == 409, (r.status_code, r.text[:300])
    assert detail(r) == msg_krock("Samlingslokalen", "2026-02-10T17:00",
                                  "2026-02-10T18:30"), r.text[:300]
    # list contract: (start, id) order, exact key set, ALL rows incl. avbokad —
    # avboka B3 first so the "incl. avbokad" clause is exercised on this data:
    assert uth.patch_status(b3["id"], "avbokad").status_code == 204
    rows = items(uth.bokningar())
    assert [row["id"] for row in rows] == [b1["id"], b3["id"]], rows  # 17:00 < 18:30
    for row in rows:
        assert set(row) == {"id", "utrymme_id", "kontaktperson", "start", "slut",
                            "deltagare", "status"}, row
    assert [row["status"] for row in rows] == ["bekräftad", "avbokad"], rows


def test_conflict_names_smallest_id_not_earliest_start(uth):
    """Covers FR-4 (10) "names the one with the SMALLEST id" with data where
    id-order and start-order DISAGREE (screening FIX-2): B_x 18:00→19:00 is
    created first (smaller id), B_y 17:00→17:30 second (larger id, EARLIER
    start); both overlap the straddling attempt 17:00→19:00, so the 409 must
    name B_x — "(2026-02-10T18:00-2026-02-10T19:00)". An implementation that
    names the min-`start` row (or the query's first row under ORDER BY start)
    names B_y here and fails; on the older data (id-order == start-order) that
    clause was vacuous."""
    u1 = _u1(uth)
    bx = uth.bokning_ok(u1["id"], "X", "2026-02-10T18:00", "2026-02-10T19:00", 5)
    by = uth.bokning_ok(u1["id"], "Y", "2026-02-10T17:00", "2026-02-10T17:30", 5)
    assert bx["id"] < by["id"] and by["start"] < bx["start"], (bx, by)  # the disagreement premise
    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "Z",
                          "start": "2026-02-10T17:00", "slut": "2026-02-10T19:00",
                          "deltagare": 5})
    assert r.status_code == 409, (r.status_code, r.text[:300])
    assert detail(r) == msg_krock("Samlingslokalen", "2026-02-10T18:00",
                                  "2026-02-10T19:00"), r.text[:300]
    # the rejected attempt stored nothing (list order is (start, id): Y first):
    assert [b["id"] for b in items(uth.bokningar())] == [by["id"], bx["id"]], \
        uth.bokningar().text[:300]


# --- acceptance #5 / E4: empty and backwards intervals are 400, never stored -

def test_empty_and_backwards_interval_400_never_stored(uth):
    """Covers acceptance #5 (FR-4 (5)(6), Q1/Q2, E4): slut == start → 400
    "bokningen kan inte vara tom — slut måste vara senare än start"; slut <
    start → 400 "start får inte vara efter slut" — well-formed but semantically
    impossible, so 400 not 422; NEVER normalized or swapped and nothing stored."""
    u1 = _u1(uth)
    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "A",
                          "start": "2026-02-12T10:00", "slut": "2026-02-12T10:00",
                          "deltagare": 5})
    assert r.status_code == 400, (r.status_code, r.text[:300])
    assert detail(r) == MSG_EMPTY_INTERVAL, r.text[:300]
    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "A",
                          "start": "2026-02-12T11:00", "slut": "2026-02-12T10:00",
                          "deltagare": 5})
    assert r.status_code == 400, (r.status_code, r.text[:300])
    assert detail(r) == MSG_BACKWARDS, r.text[:300]
    # not swapped, not extended — the list is still EMPTY:
    assert items(uth.bokningar()) == [], uth.bokningar().text[:400]


# --- acceptance #6: the pinned minute-datetime format ------------------------

def test_datetime_format_strict_per_order(uth):
    """Covers acceptance #6 (FR-4 (3)(4), Q3): shape regex AND a real calendar
    value — seconds, space separator, 24:00, 2026-02-30 and date-only all fail
    with the FR-4 message per order (start checked (3) before slut (4)); the
    valid minute form passes → 201. Malformed beats the 404/capacity/conflict
    checks that follow (order 1..10)."""
    u1 = _u1(uth)
    base = {"utrymme_id": u1["id"], "kontaktperson": "A",
            "deltagare": 5, "slut": "2026-02-10T19:00"}
    for bad in ("2026-02-10T17:00:00", "2026-02-10 17:00", "2026-02-10T24:00",
                "2026-02-30T10:00", "2026-02-10", "2026-02-10T17:00Z"):
        r = uth.post_bokning({**base, "start": bad})
        assert r.status_code == 422, (bad, r.status_code, r.text[:200])
        assert detail(r) == msg_start_fmt(), (bad, r.text[:200])
    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "A",
                          "start": "2026-02-10T17:00", "slut": "2026-02-10T18:30:00",
                          "deltagare": 5})
    assert r.status_code == 422 and detail(r) == msg_slut_fmt(), r.text[:200]
    ok = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "A",
                           "start": "2026-02-10T17:00", "slut": "2026-02-10T18:30",
                           "deltagare": 5})
    assert ok.status_code == 201, (ok.status_code, ok.text[:200])


# --- acceptance #7 / FR-8 step 4: capacity 400, exact EM DASH string ---------

def test_capacity_exact_message_and_inclusive_cap(uth):
    """Covers FR-8 step 4 + acceptance #7 (FR-4 (9)): deltagare 61 > 60 → 400
    "utrymmet Samlingslokalen tar högst 60 deltagare — angivet 61" (EM DASH
    U+2014 before "angivet"); step 5: 60 == max is VALID (cap inclusive) → 201;
    U2 (max 8) with 9 → 400 naming the stored namn verbatim."""
    u1 = _u1(uth)
    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "A",
                          "start": "2026-02-12T10:00", "slut": "2026-02-12T11:00",
                          "deltagare": 61})
    assert r.status_code == 400, (r.status_code, r.text[:300])
    assert detail(r) == msg_capacity("Samlingslokalen", 60, 61), r.text[:300]

    ok = uth.bokning_ok(u1["id"], "A", "2026-02-12T10:00", "2026-02-12T11:00", 60)
    assert ok["deltagare"] == 60, ok

    u2 = uth.utrymme_ok("Gästparkeringen", typ="gästparkering", max_deltagare=8)
    r = uth.post_bokning({"utrymme_id": u2["id"], "kontaktperson": "B",
                          "start": "2026-02-12T10:00", "slut": "2026-02-12T11:00",
                          "deltagare": 9})
    assert r.status_code == 400, (r.status_code, r.text[:300])
    assert detail(r) == msg_capacity("Gästparkeringen", 8, 9), r.text[:300]


# --- E5 / FR-8 step 4 rationale: the capacity fact comes BEFORE the conflict -

def test_capacity_checked_before_conflict_scan(uth):
    """Covers E5 (check order 9 before 10): 61 deltagare on an OVERLAPPING slot
    (B1 17:00–18:30 is live and the attempt 18:00–19:30 collides) must answer
    the 400 CAPACITY message, not 409 — the board sees the capacity fact first."""
    u1 = _u1(uth)
    uth.bokning_ok(u1["id"], "A", "2026-02-10T17:00", "2026-02-10T18:30", 20)
    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "B",
                          "start": "2026-02-10T18:00", "slut": "2026-02-10T19:30",
                          "deltagare": 61})
    assert r.status_code == 400, (
        "capacity (9) must precede the conflict scan (10); got %s %s"
        % (r.status_code, r.text[:300]))
    assert detail(r) == msg_capacity("Samlingslokalen", 60, 61), r.text[:300]


# --- acceptance #7 tail: unknown utrymme 404 fires BEFORE capacity (8 < 9) ---

def test_unknown_utrymme_404_before_capacity_check(uth):
    """Covers acceptance #7 tail (FR-4 (8) before (9)): utrymme_id 999 with
    deltagare 500 (over every plausible cap) → 404 "utrymmet finns inte" — the
    existence check fires first, never a capacity 400 for a nonexistent room."""
    _u1(uth)
    r = uth.post_bokning({"utrymme_id": 999, "kontaktperson": "A",
                          "start": "2026-02-12T10:00", "slut": "2026-02-12T11:00",
                          "deltagare": 500})
    assert r.status_code == 404, (r.status_code, r.text[:300])
    assert detail(r) == MSG_UTRYMME_404, r.text[:300]


# --- acceptance #8: the rule is per-utrymme ----------------------------------

def test_cross_utrymme_identical_interval_is_201(uth):
    """Covers acceptance #8 (FR-4): U1 booked 17:00–18:30 (live bekräftad); U2
    booked the IDENTICAL interval on the SAME evening → 201 — overlap across
    DIFFERENT utrymmen never conflicts; the rule is per-utrymme."""
    u1 = _u1(uth)
    uth.bokning_ok(u1["id"], "A", "2026-02-10T17:00", "2026-02-10T18:30", 20)
    u2 = uth.utrymme_ok("Gästparkeringen", typ="gästparkering", max_deltagare=8)
    r = uth.post_bokning({"utrymme_id": u2["id"], "kontaktperson": "B",
                          "start": "2026-02-10T17:00", "slut": "2026-02-10T18:30",
                          "deltagare": 4})
    assert r.status_code == 201, (r.status_code, r.text[:300])


# --- FR-4 pinned order 1–2 + "status is NEVER client-set" --------------------

def test_bokning_validation_order_and_status_never_client_set(uth):
    """Covers FR-4 order (1)(2) + the first-failure rule + FR-4's status pin:
    non-integer utrymme_id (1) beats blank kontaktperson (2) beats malformed
    start (3); deltagare "två"/0 hit (7) only when all before them pass; and a
    "status" key in the body is IGNORED — a created bokning is always bekräftad."""
    u1 = _u1(uth)
    r = uth.post_bokning({"utrymme_id": "x", "kontaktperson": "", "start": "x",
                          "slut": "x", "deltagare": 1})
    assert r.status_code == 422 and detail(r) == MSG_UTRYMME_ID_HELTAL, r.text[:300]
    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "   ",
                          "start": "2026-02-12T10:00", "slut": "2026-02-12T11:00",
                          "deltagare": 5})
    assert r.status_code == 422 and detail(r) == MSG_KONTAKTPERSON_EMPTY, r.text[:300]
    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "A",
                          "start": "x", "slut": "2026-02-12T11:00", "deltagare": 5})
    assert r.status_code == 422 and detail(r) == msg_start_fmt(), r.text[:300]
    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "A",
                          "start": "2026-02-12T10:00", "slut": "2026-02-12T11:00",
                          "deltagare": "två"})
    assert r.status_code == 422 and detail(r) == MSG_DELTARE_HELTAL, r.text[:300]
    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "A",
                          "start": "2026-02-12T10:00", "slut": "2026-02-12T11:00",
                          "deltagare": 0})
    assert r.status_code == 422 and detail(r) == MSG_DELTARE_POS, r.text[:300]

    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "A",
                          "start": "2026-02-12T10:00", "slut": "2026-02-12T11:00",
                          "deltagare": 5, "status": "avbokad"})
    assert r.status_code == 201, (r.status_code, r.text[:300])
    assert r.json()["status"] == "bekräftad", (
        "FR-4: status is NEVER client-set — got %r" % (r.json(),))
    # an integer-valued float utrymme_id/deltagare follows the FR-2 numeric rule:
    r = uth.post_bokning({"utrymme_id": float(u1["id"]), "kontaktperson": "B",
                          "start": "2026-02-13T10:00", "slut": "2026-02-13T11:00",
                          "deltagare": 7.0})
    assert r.status_code == 201, (r.status_code, r.text[:300])


# --- FIX-5: the remaining pinned first-failure-wins flips of FR-4 order 1..10 -

def test_validation_order_flips_start_beats_slut_and_404_empty_beats_deltagare(uth):
    """Covers FR-4's pinned order clause "FIRST failure wins" on the four flips
    the earlier legs left unproven (screening FIX-5):
    (3) before (4): BOTH start and slut malformed → the START message;
    (3) before (8): malformed start on utrymme_id 999 → the start 422, never the
        404 (test_datetime_format_strict_per_order's docstring claims this order
        but no leg exercised it — vacuous claim, now closed);
    (5) before (7): slut == start AND deltagare 0 → the 400 empty-interval
        message, not the 422 deltagare one (400 vs 422 makes it unambiguous);
    (7) before (8): non-integer deltagare "två" on utrymme_id 999 → the heltal
        422, never the 404. Each flip stays green on an implementation that
        re-orders these checks; together they pin the table."""
    u1 = _u1(uth)
    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "A",
                          "start": "2026-02-30T10:00", "slut": "2026-02-31T11:00",
                          "deltagare": 5})
    assert r.status_code == 422, (r.status_code, r.text[:300])
    assert detail(r) == msg_start_fmt(), (
        "FR-4 order: (3) start malformed must raise before (4) slut: %s" % r.text[:300])

    r = uth.post_bokning({"utrymme_id": 999, "kontaktperson": "A",
                          "start": "2026-02-30T10:00", "slut": "2026-02-12T11:00",
                          "deltagare": 5})
    assert r.status_code == 422 and detail(r) == msg_start_fmt(), (
        "FR-4 order: (3) fires before (8) 404; got %s %s" % (r.status_code, r.text[:300]))

    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "A",
                          "start": "2026-02-12T10:00", "slut": "2026-02-12T10:00",
                          "deltagare": 0})
    assert r.status_code == 400, (
        "FR-4 order: (5) empty interval (400) fires before (7) deltagare (422); "
        "got %s %s" % (r.status_code, r.text[:300]))
    assert detail(r) == MSG_EMPTY_INTERVAL, r.text[:300]

    r = uth.post_bokning({"utrymme_id": 999, "kontaktperson": "A",
                          "start": "2026-02-12T10:00", "slut": "2026-02-12T11:00",
                          "deltagare": "två"})
    assert r.status_code == 422 and detail(r) == MSG_DELTARE_HELTAL, (
        "FR-4 order: (7) heltal fires before (8) 404; got %s %s"
        % (r.status_code, r.text[:300]))
