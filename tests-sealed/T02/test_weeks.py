"""Week-string validation and assignment lookup errors (FR-14, FR-20, EB-3, EB-9)."""

INVALID_WEEKS = ["2026-07", "2026-W5", "2026-W54", "2025-W53", "not-a-week", "2026-w02", "2026-W00"]


def test_fr14_invalid_weeks_rejected_everywhere(srv):
    """Covers FR-14, EB-3.

    Malformed or non-existent ISO weeks return 400 from POST /api/assign,
    GET /api/assignments and the done route. 2025-W53 is rejected although
    the shape matches; 2026-W00/2026-W54 fail the numbering range.
    """
    for week in INVALID_WEEKS:
        r = srv.post_empty("/api/assign?week=" + week)
        assert r.status_code == 400, "assign {!r} got {}".format(week, r.status_code)
        r = srv.get("/api/assignments/" + week)
        assert r.status_code == 400, "get {!r} got {}".format(week, r.status_code)
        r = srv.post_empty("/api/assignments/{}/done/1".format(week))
        assert r.status_code == 400, "done {!r} got {}".format(week, r.status_code)


def test_fr14_valid_special_weeks(seeded):
    """Covers FR-14, FR-15, EB-3.

    2026-W53 exists (2026 has 53 ISO weeks) and 2031-W01 (far future) is
    not an error — both schedule normally with the seeded chores.
    """
    srv, ids = seeded
    for week in ("2026-W53", "2031-W01"):
        body = srv.assign(week)
        assert body["week"] == week
        assert [e["chore_id"] for e in body["entries"]] == [1, 2, 3]


def test_fr20_eb9_never_assigned_404_unknown_member_404(srv):
    """Covers FR-20, FR-9, EB-9.

    GET a valid never-assigned week: 404. DELETE an unknown member id:
    404. After assigning, the week reads back 200.
    """
    r = srv.get("/api/assignments/2026-W10")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/json")

    srv.assign("2026-W10")
    r = srv.get("/api/assignments/2026-W10")
    assert r.status_code == 200
    assert r.json()["week"] == "2026-W10"

    assert srv.delete("/api/members/12345").status_code == 404
