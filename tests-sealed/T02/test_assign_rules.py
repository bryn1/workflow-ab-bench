"""Scheduling rules: due intervals across weeks, pick order, tie-breaks,
empty-set behaviour, done-conflict errors."""

W02 = "2026-W02"
W03 = "2026-W03"
W04 = "2026-W04"
W05 = "2026-W05"


def test_fr16_fr23_done_changes_later_weeks(seeded):
    """Covers FR-16, FR-23.

    Done marks in W02 gate later weeks by interval: Diskmaskinen
    (days 7 -> interval 1) is due again in W03; Soptunnan (14 -> 2) is
    absent in W03 but back in W04; Dammsuga (21 -> 3) absent until W05.
    """
    srv, ids = seeded
    srv.assign(W02)
    for cid in (1, 2, 3):
        srv.mark_done(W02, cid)

    def due_chore_ids(week):
        return [e["chore_id"] for e in srv.assign(week)["entries"]]

    assert due_chore_ids(W03) == [1]
    assert due_chore_ids(W04) == [1, 2]
    assert due_chore_ids(W05) == [1, 2, 3]


def test_fr18_zero_members_empty_schedule(srv):
    """Covers FR-18, EB-6.

    Zero members with due chores: 200 with "entries": [] — a valid empty
    schedule, not an error.
    """
    srv.add_chore("Soptunnan", 5, 7)
    body = srv.assign(W02)
    assert body == {"week": W02, "entries": []}


def test_fr18_eb5_empty_chore_set(srv):
    """Covers FR-15, FR-18, EB-5.

    Members exist, no chores: POST /api/assign is 200 with "entries": [].
    """
    srv.add_member("Alice")
    body = srv.assign(W02)
    assert body == {"week": W02, "entries": []}


def test_fr17_fr18_weight_order_alpha_tie(srv):
    """Covers FR-17, FR-18.

    Chores are placed weight desc, then name asc; each goes to the member
    with the smallest projected load; ties break alphabetically by name.
    (The no-per-member-cap leg of FR-18 is asserted by the worked-example
    test where Bo receives two chores in one week.)
    """
    for name in ("Ce", "Alice", "Bo"):
        srv.add_member(name)
    # Processing order: Tunga(5) first, then A-chore and B-chore (weight 3,
    # name asc). Tunga -> Alice (tie at 0, alphabetical). A-chore -> Bo
    # (0 < 5, tie with Ce breaks alphabetically). B-chore -> Ce (0 < 3).
    srv.add_chore("Tunga", 5, 7)
    srv.add_chore("A-chore", 3, 7)
    srv.add_chore("B-chore", 3, 7)

    body = srv.assign(W02)
    assert body["entries"] == [
        {"chore_id": 1, "chore_name": "Tunga", "weight": 5, "member": "Alice", "done": False},
        {"chore_id": 2, "chore_name": "A-chore", "weight": 3, "member": "Bo", "done": False},
        {"chore_id": 3, "chore_name": "B-chore", "weight": 3, "member": "Ce", "done": False},
    ]


def test_fr22_eb7_done_conflicts_flip_nothing(seeded):
    """Covers FR-22, EB-7, FR-20-adjacent.

    Done on a never-assigned week, on a chore absent from the week, and a
    second done on an already-done entry: each 409 and flips nothing.

    (Premise corrected 2026-12-17 per the FR-16/Q5 spec erratum, MC 13495:
    with only chore 1 done in W02, all three chores are due in W03, so chore
    2 HAS an entry there — its done mark is exercised as the 200 success
    path, and the absent-chore leg uses a chore id with no entry.)
    """
    srv, ids = seeded

    # Never-assigned week.
    r = srv.post_empty("/api/assignments/{}/done/1".format(W04))
    assert r.status_code == 409

    # Assign W03 after W02 done marks: per FR-16 branch 1 all three chores
    # are due there (chores 2 and 3 have no done record at all).
    srv.assign(W02)
    srv.mark_done(W02, 1)
    w03 = srv.assign(W03)
    assert [e["chore_id"] for e in w03["entries"]] == [1, 2, 3]

    # Chore 2 (Soptunnan, picked to Alice) has a pending entry in W03: the
    # done mark is a 200 and flips exactly that entry.
    done = srv.mark_done(W03, 2)
    assert done["week"] == W03 and done["chore_id"] == 2 and done["done"] is True
    week = srv.get("/api/assignments/" + W03).json()
    assert [e["done"] for e in week["entries"]] == [False, True, False]

    # Chore 99 has no entry in W03's schedule.
    r = srv.post_empty("/api/assignments/{}/done/99".format(W03))
    assert r.status_code == 409

    # Already done (W02 chore 1).
    r = srv.post_empty("/api/assignments/{}/done/1".format(W02))
    assert r.status_code == 409

    # Nothing further flipped: fairness still shows only the two done marks
    # (Bo load 3 from W02 chore 1, Alice load 5 from W03 chore 2).
    fair = srv.get("/api/fairness").json()
    assert [(m["name"], m["load"]) for m in fair["members"]] == [("Alice", 5), ("Bo", 3)]
    assert fair["mean"] == 4.0 and fair["spread"] == 2.0


def test_fr21_done_body_and_visibility(seeded):
    """Covers FR-21.

    Marking done returns 200 with {"week","chore_id","done":true} and the
    change is visible in GET /api/assignments and GET /api/fairness.
    """
    srv, ids = seeded
    srv.assign(W02)

    before = srv.get("/api/fairness").json()
    assert [m["load"] for m in before["members"]] == [0, 0]

    body = srv.mark_done(W02, 2)  # Soptunnan, member Alice
    assert body["week"] == W02 and body["chore_id"] == 2 and body["done"] is True

    week = srv.get("/api/assignments/" + W02).json()
    assert [e["done"] for e in week["entries"]] == [False, True, False]

    after = srv.get("/api/fairness").json()
    assert [m["load"] for m in after["members"]] == [5, 0]
