"""Mid-rotation member removal, history preservation, persistence semantics
(FR-26, EB-8, FR-19, FR-28)."""

W02 = "2026-W02"


def test_fr26_eb8_midweek_removal_rebalances(srv):
    """Covers FR-26, EB-8, FR-19.

    Three members, W02 rota built, one chore done by the member who then
    moves out. Re-assign after the DELETE: the done entry is preserved
    verbatim (still showing the departed name), the pending chores are
    re-picked among remaining members, the departed member disappears from
    members and fairness, and no pending entry names them.
    """
    for name in ("Alice", "Bo", "Ce"):
        srv.add_member(name)
    srv.add_chore("Tunga", 5, 7)   # id 1
    srv.add_chore("Latt", 1, 7)    # id 2
    srv.add_chore("Mellan", 3, 7)  # id 3

    body = srv.assign(W02)
    picks = {e["chore_id"]: e["member"] for e in body["entries"]}
    # Tunga(5)->Alice, Mellan(3)->Bo, Latt(1)->Ce by projected-load rule.
    assert picks == {1: "Alice", 3: "Bo", 2: "Ce"}

    srv.mark_done(W02, 1)  # Alice's chore done — history of the mover-out

    r = srv.delete("/api/members/1")  # Alice moves out (3 -> 2 members: 204)
    assert r.status_code == 204

    again = srv.assign(W02)
    entries = {e["chore_id"]: e for e in again["entries"]}
    # Done entry preserved verbatim, departed name intact.
    assert entries[1] == {"chore_id": 1, "chore_name": "Tunga", "weight": 5,
                          "member": "Alice", "done": True}
    # Pending chores re-picked among remaining members, exactly per
    # FR-17/FR-18 (MC 13495 P2 fix — membership-only was blind to a wrong
    # projected order): Bo and Ce both at done-history 0, Mellan(3) is
    # processed first (weight desc) and goes to Bo on the alphabetical tie,
    # then Latt(1) goes to Ce (0 < 3).
    assert entries[3]["member"] == "Bo"
    assert entries[2]["member"] == "Ce"
    assert all(e["member"] != "Alice" for e in again["entries"] if not e["done"])

    assert srv.get("/api/members").json() == [{"id": 2, "name": "Bo"}, {"id": 3, "name": "Ce"}]
    fair = srv.get("/api/fairness").json()
    # Fairness covers the CURRENT household only; Alice's done history is
    # not charged to anyone remaining.
    assert [m["name"] for m in fair["members"]] == ["Bo", "Ce"]
    assert [m["load"] for m in fair["members"]] == [0, 0]


def test_fr26_no_later_week_names_deleted_member(srv):
    """Covers FR-26.

    After removal, a brand-new later week's rota never names the deleted
    member, and stored past weeks keep showing them unchanged.
    """
    srv.add_member("Alice")
    srv.add_member("Bo")
    srv.add_chore("Soptunnan", 5, 7)

    w01 = srv.assign("2026-W01")
    assert [e["member"] for e in w01["entries"]] == ["Alice"]  # tie -> alphabetical
    srv.mark_done("2026-W01", 1)

    assert srv.delete("/api/members/1").status_code == 204

    w02 = srv.assign("2026-W02")
    assert [e["member"] for e in w02["entries"]] == ["Bo"]
    # Past week untouched by the deletion.
    past = srv.get("/api/assignments/2026-W01").json()
    assert past["entries"][0]["member"] == "Alice"
    assert past["entries"][0]["done"] is True


def test_fr28_db_path_and_factory_empty(srv):
    """Covers FR-28, FR-4, FR-13.

    State lives in the SQLite file named by the harness DB env: a restart
    on the same file keeps members/chores and a done-marked week; deleting
    the file while the service is stopped yields a factory-empty service
    ([] members, [] chores, fairness nulls).
    """
    srv.add_member("Alice")
    srv.add_chore("Diskmaskinen", 3, 7)
    srv.assign(W02)
    srv.mark_done(W02, 1)

    srv.restart(wipe_db=False)
    assert srv.get("/api/members").json() == [{"id": 1, "name": "Alice"}]
    assert len(srv.get("/api/chores").json()) == 1
    fair = srv.get("/api/fairness").json()
    assert fair["members"][0]["load"] == 3, "done work must survive restart"

    srv.restart(wipe_db=True)
    assert srv.get("/api/members").json() == []
    assert srv.get("/api/chores").json() == []
    assert srv.get("/api/fairness").json() == {"members": [], "mean": None, "spread": None}
    assert srv.get("/api/assignments/" + W02).status_code == 404
