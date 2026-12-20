"""FR-3 — DELETE /api/uthyrning/utrymmen/{id}?as_of= (acceptance row #14; FR-8
steps 15, 15b, 15c; edge row E7; clarifications Q9; pins P-6, P-7, P-10).

The guard: while ANY bekräftad booking of the utrymme has slut STRICTLY after
the reference instant (an in-progress booking's slut is still ahead, so it
blocks) → 409 "utrymmet har framtida bokningar". avbokad rows never block,
whatever their times. Boundary pinned strict: a booking ending exactly AT the
reference is already history (steps 15/15b probe one minute apart). On 204 the
delete CASCADE-deletes every bokning row of the utrymme — bekräftade AND
avbokade — and frees its namn for reuse.
"""
from t14_pins import MSG_FRAMTIDA, MSG_UTRYMME_404, detail, items, msg_duplicate


def _fr8_delete_state(uth):
    """FR-8 steps 1–7 + step 9 (U2's D): U1 holds live B3, B4' plus avbokad B1;
    U2 holds D. Returns (u1, u2, b1, b3, b4)."""
    u1 = uth.utrymme_ok("Samlingslokalen", typ="samlingslokal", max_deltagare=60)
    u2 = uth.utrymme_ok("Gästparkeringen", typ="gästparkering", max_deltagare=8)
    b1 = uth.bokning_ok(u1["id"], "A", "2026-02-10T17:00", "2026-02-10T18:30", 20)
    b3 = uth.bokning_ok(u1["id"], "C", "2026-02-10T18:30", "2026-02-10T20:45", 45)
    b4 = uth.bokning_ok(u1["id"], "D", "2026-02-12T10:00", "2026-02-12T11:00", 60)
    assert uth.patch_status(b1["id"], "avbokad").status_code == 204
    uth.bokning_ok(u2["id"], "F", "2026-02-28T23:00", "2026-03-01T01:15", 4)  # D
    return u1, u2, b1, b3, b4


def test_delete_guard_boundary_flip_and_pinned_cascade(uth):
    """Covers FR-8 steps 15/15b/15c + acceptance #14 (E7): as_of 10:59 → 409
    (B4'.slut 11:00 > ref); as_of 19:00 → 409 in-progress probe (B3 mid-booking
    18:30 ≤ ref < 20:45 → slut > ref); as_of 11:00 → 204 because B4'.slut == ref
    is strict-greater history (the 409↔204 flip, one minute apart). The 204
    cascades EVERY U1 row — the avbokad B1 included; U2's rows survive; the
    freed namn re-POSTs → 201. avbokad never blocks: a utrymme whose only
    booking is a FUTURE avbokad row deletes at as_of far before its slut."""
    u1, u2, b1, b3, b4 = _fr8_delete_state(uth)
    # a room whose only row is a FUTURE avbokad booking: times never block (Q9)
    u4 = uth.utrymme_ok("Groventre Norr", typ="groventre", max_deltagare=4)
    f = uth.bokning_ok(u4["id"], "H", "2099-01-01T10:00", "2099-01-01T12:00", 1)
    assert uth.patch_status(f["id"], "avbokad").status_code == 204

    r = uth.delete_utrymme(u1["id"], as_of="2026-02-12T10:59")
    assert r.status_code == 409 and detail(r) == MSG_FRAMTIDA, (r.status_code, r.text[:300])
    r = uth.delete_utrymme(u1["id"], as_of="2026-02-10T19:00")
    assert r.status_code == 409 and detail(r) == MSG_FRAMTIDA, r.text[:300]

    # the avbokad room deletes despite its 2099 timestamps:
    assert uth.delete_utrymme(u4["id"], as_of="2026-01-01T00:00").status_code == 204

    r = uth.delete_utrymme(u1["id"], as_of="2026-02-12T11:00")
    assert r.status_code == 204, (r.status_code, r.text[:300])
    assert r.content in (b"", None), "204 carries no body, got %r" % (r.text[:200],)

    # cascade pinned: NO bokningar row of the dead utrymme survives, including
    # the avbokad history row; U2's D survives.
    rows = items(uth.bokningar())
    assert all(row["utrymme_id"] != u1["id"] for row in rows), (
        "cascade must remove bekräftade AND avbokade rows; still present: %r" % (rows,))
    assert len(rows) == 1 and rows[0]["utrymme_id"] == u2["id"], rows  # only U2's D
    # the utrymme list lost U1 (u4 was deleted earlier in this leg):
    assert [x["id"] for x in items(uth.utrymmen())] == [u2["id"]], (
        uth.utrymmen().text[:300])
    # the namn is freed: the registry is a live list, not an immutable ledger
    r = uth.post_utrymme({"namn": "Samlingslokalen", "typ": "samlingslokal",
                          "max_deltagare": 60})
    assert r.status_code == 201, (r.status_code, r.text[:300])
    assert r.json()["id"] != u1["id"], r.json()


def test_delete_unknown_id_404_and_malformed_as_of_422(uth):
    """Covers acceptance #14 tail (FR-3): unknown id → 404 "utrymmet finns
    inte"; unknown id WITH a valid as_of → still 404 (the 404 fires before the
    guard); a malformed as_of on an existing utrymme → 422 with the pinned
    as_of format message (shape AND real calendar value, FR-4 format); the
    utrymme is untouched after the 422."""
    r = uth.delete_utrymme(9999)
    assert r.status_code == 404 and detail(r) == MSG_UTRYMME_404, r.text[:300]
    r = uth.delete_utrymme(9999, as_of="2026-02-12T11:00")
    assert r.status_code == 404, "unknown id + as_of: 404 before guard (acc #14)"
    assert detail(r) == MSG_UTRYMME_404, r.text[:300]

    u1 = uth.utrymme_ok("Samlingslokalen")
    for bad in ("2026-02-12T11:00:00", "2026-02-30T10:00", "2026-02-12 10:00",
                "2026-02-12T24:00", "2026-02-12"):
        r = uth.delete_utrymme(u1["id"], as_of=bad)
        assert r.status_code == 422, (bad, r.status_code, r.text[:200])
        assert detail(r) == ("as_of måste vara ett giltigt datum och tid på "
                             "formatet YYYY-MM-DDTHH:MM"), (bad, r.text[:200])
    # still there (no delete happened):
    assert [x["id"] for x in items(uth.utrymmen())] == [u1["id"]], uth.utrymmen().text[:300]


def test_delete_guard_blocks_booking_not_yet_started(uth):
    """Covers FR-3 + E7 + Q9 with a row whose start is ENTIRELY after the
    reference instant (screening FIX-1): the guard is pinned as `status =
    'bekräftad' AND slut > ref` ONLY — one bekräftad booking 2099-01-01T10:00 →
    12:00 against as_of 2026-01-01T00:00 → 409 "utrymmet har framtida
    bokningar". An in-progress-only guard (`start <= ref < slut`) survives every
    other leg in this suite (all their blocking rows have start <= ref) yet
    204-deletes THIS room and cascade-erases its future booking; here it must
    not. The 409 leaves room and row untouched."""
    u = uth.utrymme_ok("Samlingslokalen")
    b = uth.bokning_ok(u["id"], "A", "2099-01-01T10:00", "2099-01-01T12:00", 1)
    r = uth.delete_utrymme(u["id"], as_of="2026-01-01T00:00")
    assert r.status_code == 409 and detail(r) == MSG_FRAMTIDA, (r.status_code, r.text[:300])
    # a refused delete changes NOTHING: the room and its only future row remain
    assert [x["id"] for x in items(uth.utrymmen())] == [u["id"]], uth.utrymmen().text[:300]
    rows = items(uth.bokningar())
    assert len(rows) == 1 and rows[0]["id"] == b["id"], rows
    assert rows[0]["status"] == "bekräftad", rows[0]
