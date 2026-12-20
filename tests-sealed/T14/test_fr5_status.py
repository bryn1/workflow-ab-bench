"""FR-5 — the one-way status machine (acceptance rows #9, #10; FR-8 steps 6–7;
clarifications Q7; edge row E2).

bekräftad → avbokad is the ONLY legal transition: 204, the row SURVIVES as
"avbokad" (history); every other pair 409s with its pinned Swedish word. An
avbokad row is invisible to conflict/calendar/statistik yet stays in the full
list, and its exact interval becomes re-bookable (E2: history and free slot
coexist).
"""
from t14_pins import (MSG_BOKNING_404, MSG_OMGORA_NY, MSG_REDAN_AVBOKAD,
                      MSG_REDAN_BEKRAFTAD, MSG_STATUS_ORD, detail, items)


def _booked(uth):
    u1 = uth.utrymme_ok("Samlingslokalen", typ="samlingslokal", max_deltagare=60)
    b1 = uth.bokning_ok(u1["id"], "Anna", "2026-02-10T17:00", "2026-02-10T18:30", 20)
    return u1, b1


def test_avboka_204_row_survives_as_history(uth):
    """Covers acceptance #9 first legs (FR-5, Q7): avboka bekräftad row → 204
    with NO body; GET /bokningar still lists the row, status now "avbokad" —
    cancellation frees the TIME, never deletes the HISTORY."""
    _, b1 = _booked(uth)
    r = uth.patch_status(b1["id"], "avbokad")
    assert r.status_code == 204, (r.status_code, r.text[:300])
    assert r.content in (b"", None), "204 must carry no body, got %r" % (r.text[:200],)
    rows = items(uth.bokningar())
    assert len(rows) == 1 and rows[0]["id"] == b1["id"], rows
    assert rows[0]["status"] == "avbokad", rows[0]


def test_status_machine_all_illegal_pairs_409(uth):
    """Covers acceptance #9 (FR-5 table): bekräftad→bekräftad 409 "bokningen är
    redan bekräftad"; bekräftad→avbokad→… the reverse avbokad→bekräftad 409
    "bokningen är avbokad — gör en ny bokning i stället" (re-confirm is
    impossible — re-book with a NEW POST); avbokad→avbokad 409 "bokningen är
    redan avbokad" (twice-cancelled is never a silent 200)."""
    _, b1 = _booked(uth)
    r = uth.patch_status(b1["id"], "bekräftad")
    assert r.status_code == 409 and detail(r) == MSG_REDAN_BEKRAFTAD, r.text[:300]
    assert uth.patch_status(b1["id"], "avbokad").status_code == 204
    r = uth.patch_status(b1["id"], "avbokad")
    assert r.status_code == 409 and detail(r) == MSG_REDAN_AVBOKAD, r.text[:300]
    r = uth.patch_status(b1["id"], "bekräftad")
    assert r.status_code == 409 and detail(r) == MSG_OMGORA_NY, r.text[:300]
    # the row is still the same single avbokad history row after the failed flips:
    rows = items(uth.bokningar())
    assert len(rows) == 1 and rows[0]["status"] == "avbokad", rows


def test_status_unknown_word_422_and_unknown_id_404(uth):
    """Covers acceptance #9 tail (FR-5 check order): unknown bokning id → 404
    "bokningen finns inte" (404 fires FIRST — even with a valid word); a word
    outside the two machine words → 422 "status måste vara bekräftad eller
    avbokad"; a missing status KEY → the FastAPI default {"detail": [...]}."""
    _, b1 = _booked(uth)
    r = uth.patch_status(9999, "avbokad")
    assert r.status_code == 404 and detail(r) == MSG_BOKNING_404, r.text[:300]
    r = uth.patch_status(9999, "klar")
    assert r.status_code == 404, "404 (unknown id) must fire before the word 422"
    r = uth.patch_status(b1["id"], "klar")
    assert r.status_code == 422 and detail(r) == MSG_STATUS_ORD, r.text[:300]
    r = uth.api.patch(f"/api/uthyrning/bokningar/{b1['id']}/status", json={})
    assert r.status_code == 422 and isinstance(r.json().get("detail"), list), r.text[:300]
    # English synonyms are not machine words (clarifications "Status wording"):
    r = uth.patch_status(b1["id"], "cancelled")
    assert r.status_code == 422 and detail(r) == MSG_STATUS_ORD, r.text[:300]


def test_rebook_identical_interval_after_avbokad_201(uth):
    """Covers FR-8 step 7 / acceptance #10 / E2: after avbokad, POST of the
    IDENTICAL interval (17:00→18:30) → 201 bekräftad — avbokad rows are
    invisible to the conflict rule — and the avbokad row is STILL in the list
    untouched. The B3 adjacency (step-3 math) still holds against the new row:
    B5.slut 18:30 == B3.start is legal again on the way back."""
    u1, b1 = _booked(uth)
    b3 = uth.bokning_ok(u1["id"], "C", "2026-02-10T18:30", "2026-02-10T20:45", 45)
    assert uth.patch_status(b1["id"], "avbokad").status_code == 204
    r = uth.post_bokning({"utrymme_id": u1["id"], "kontaktperson": "E",
                          "start": "2026-02-10T17:00", "slut": "2026-02-10T18:30",
                          "deltagare": 24})
    assert r.status_code == 201, (r.status_code, r.text[:300])
    assert r.json()["status"] == "bekräftad", r.text[:300]
    b5 = r.json()
    rows = {row["id"]: row for row in items(uth.bokningar())}
    assert rows[b1["id"]]["status"] == "avbokad", "history row must survive untouched"
    assert rows[b1["id"]]["kontaktperson"] == "Anna", rows[b1["id"]]
    assert rows[b3["id"]]["status"] == "bekräftad", rows[b3["id"]]
    # FIX-3: the SAME list, read as an ORDERED sequence, pins the (start, id)
    # sort's id-tiebreak: B1 (avbokad, 17:00, smallest id) and the new B5
    # (identical 17:00 start, larger id) must come in id order, then B3 (18:30).
    # Every previously order-asserted list in this suite had distinct starts, so
    # an `ORDER BY start`-only implementation survived — and an `ORDER BY id`
    # one survives the old dict-keyed read here; this assert closes both.
    assert b1["start"] == b5["start"] and b1["id"] < b5["id"], (b1, b5)  # the tie premise
    ordered = items(uth.bokningar())
    assert [row["id"] for row in ordered] == [b1["id"], b5["id"], b3["id"]], ordered


# --- FIX-4: the pinned ABSENT routes (rows are immutable except the flip) -----

def test_no_put_or_delete_route_mutates_bokningar_or_utrymmen(api, uth):
    """Covers FR-5 "there is NO PUT/DELETE endpoint for bokningar — rows are
    immutable except this status flip, and are removed only by the FR-3 cascade"
    and §Non-goals "No editing of bookings: no PUT/DELETE on bokningar; … No
    editing of utrymmen: no PUT" (screening FIX-4). Note on the asserted code:
    the SPEC pins the ABSENCE of these routes, not a status word — "405"
    appears nowhere in spec/clarifications. The endpoint contract's own answer
    is what is pinned here: on the frozen route table + the SPA static mount
    (spec §Context: static SPA served from `web/`), FastAPI answers 405 Method
    Not Allowed for every PUT/DELETE on these paths — there is no path where
    PUT/DELETE is registered. The mutation-killing clause is the survival
    check: an implementation exposing a row-deleting DELETE
    /api/uthyrning/bokningar/{id} answers 204/200 and the row would be gone;
    today's legs would all stay green — this one cannot."""
    u1, b1 = _booked(uth)
    for method, call in (
            ("PUT", lambda: api.put(f"/api/uthyrning/bokningar/{b1['id']}/status",
                                    json={"status": "avbokad"})),
            ("PUT", lambda: api.put(f"/api/uthyrning/bokningar/{b1['id']}",
                                    json={"kontaktperson": "hacked"})),
            ("DELETE", lambda: api.delete(f"/api/uthyrning/bokningar/{b1['id']}")),
            ("PUT", lambda: api.put(f"/api/uthyrning/utrymmen/{u1['id']}",
                                    json={"namn": "Bytt namn", "typ": "groventre",
                                          "max_deltagare": 3}))):
        r = call()
        assert r.status_code == 405, (
            "%s %s must be method-not-allowed (route must not exist); got %s %s"
            % (method, r.url, r.status_code, r.text[:200]))
    # nothing mutated: the bokning is the same bekräftad row …
    rows = items(uth.bokningar())
    assert len(rows) == 1 and rows[0]["id"] == b1["id"], rows
    assert rows[0]["status"] == "bekräftad" and rows[0]["kontaktperson"] == "Anna", rows[0]
    # … and the utrymme keeps its stored fields (no edit happened):
    utrymmen = items(uth.utrymmen())
    assert len(utrymmen) == 1 and utrymmen[0]["id"] == u1["id"], utrymmen
    assert utrymmen[0]["namn"] == "Samlingslokalen" and utrymmen[0]["typ"] == "samlingslokal", \
        utrymmen[0]
