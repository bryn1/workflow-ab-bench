"""Worked example from spec §Data and seed hooks — asserted verbatim.

The deterministic fairness arithmetic every other claim is checked against.
"""

W02 = "2026-W02"
W03 = "2026-W03"


def test_fr15_worked_example_all_due_w02(seeded):
    """Covers FR-15, FR-16, FR-17, FR-18 — worked example step 1 verbatim.

    All three chores due in 2026-W02. Process order weight desc:
    Soptunnan(5) -> Alice (alphabetical tie at 0), Diskmaskinen(3) -> Bo
    (0 < 5), Dammsuga(2) -> Bo (3 < 5). Entries ordered by chore_id.
    """
    srv, ids = seeded
    body = srv.assign(W02)
    assert body["week"] == W02
    assert body["entries"] == [
        {"chore_id": 1, "chore_name": "Diskmaskinen", "weight": 3, "member": "Bo", "done": False},
        {"chore_id": 2, "chore_name": "Soptunnan", "weight": 5, "member": "Alice", "done": False},
        {"chore_id": 3, "chore_name": "Dammsuga", "weight": 2, "member": "Bo", "done": False},
    ]
    # FR-15: GET returns the identical body.
    got = srv.get("/api/assignments/" + W02)
    assert got.status_code == 200
    assert got.json() == body


def test_fr21_worked_example_done_fairness(seeded):
    """Covers FR-21, FR-24 — worked example step 2 verbatim.

    Done Diskmaskinen in W02: 200; fairness Alice load 0 deviation -1.5,
    Bo load 3 deviation 1.5, mean 1.5, spread 3.0.
    """
    srv, ids = seeded
    srv.assign(W02)
    done = srv.mark_done(W02, 1)
    assert done["week"] == W02
    assert done["chore_id"] == 1
    assert done["done"] is True

    # Visible in GET /api/assignments (FR-21).
    week = srv.get("/api/assignments/" + W02).json()
    assert week["entries"][0] == {
        "chore_id": 1, "chore_name": "Diskmaskinen", "weight": 3, "member": "Bo", "done": True,
    }

    fair = srv.get("/api/fairness")
    assert fair.status_code == 200
    body = fair.json()
    assert body["mean"] == 1.5
    assert body["spread"] == 3.0
    assert body["members"] == [
        {"id": 1, "name": "Alice", "load": 0, "deviation": -1.5},
        {"id": 2, "name": "Bo", "load": 3, "deviation": 1.5},
    ]


def test_fr16_worked_example_all_due_w03_never_done_leg(seeded):
    """Covers FR-16, FR-23, FR-17, FR-18 — worked example step 3 (corrected:
    spec erratum 2026-12-17, MC 13495 — the step previously claimed only
    Diskmaskinen was due, contradicting FR-16 branch 1 and FROZEN Q5).

    After W02 done marks only chore 1 is done, so in 2026-W03 ALL THREE chores
    are due: Diskmaskinen by interval (weeks_since 1 >= interval 1), Soptunnan
    and Dammsuga via the never-done branch (no done record; assigned-not-done
    in W02 does not anchor an interval). Process order weight desc from done
    history Alice 0 / Bo 3: Soptunnan -> Alice (0 < 3) -> 5, Diskmaskinen ->
    Bo (3 < 5) -> 6, Dammsuga -> Alice (5 < 6) -> 7. Entries by chore_id.
    """
    srv, ids = seeded
    srv.assign(W02)
    srv.mark_done(W02, 1)

    body = srv.assign(W03)
    assert body["week"] == W03
    assert body["entries"] == [
        {"chore_id": 1, "chore_name": "Diskmaskinen", "weight": 3, "member": "Bo", "done": False},
        {"chore_id": 2, "chore_name": "Soptunnan", "weight": 5, "member": "Alice", "done": False},
        {"chore_id": 3, "chore_name": "Dammsuga", "weight": 2, "member": "Alice", "done": False},
    ]


def test_fr19_worked_example_reassign_reproduces(seeded):
    """Covers FR-19, FR-27 — worked example step 4 verbatim.

    Re-POST assign W02 with unchanged household reproduces step-1
    pairings entry by entry, with the step-2 entry preserved done=true and
    everything else not done.
    """
    srv, ids = seeded
    step1 = srv.assign(W02)
    srv.mark_done(W02, 1)

    again = srv.assign(W02)
    assert again["week"] == W02
    assert again["entries"] == [
        {"chore_id": 1, "chore_name": "Diskmaskinen", "weight": 3, "member": "Bo", "done": True},
        {"chore_id": 2, "chore_name": "Soptunnan", "weight": 5, "member": "Alice", "done": False},
        {"chore_id": 3, "chore_name": "Dammsuga", "weight": 2, "member": "Bo", "done": False},
    ]
    # Pairings identical to step 1, chore-to-member.
    assert [(e["chore_id"], e["member"]) for e in again["entries"]] == \
           [(e["chore_id"], e["member"]) for e in step1["entries"]]
    # A third recompute is byte-identical (determinism).
    third = srv.assign(W02)
    assert third == again
