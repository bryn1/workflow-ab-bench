"""Fairness report arithmetic (FR-24, FR-25) beyond the worked example."""


def test_fr25_zero_members_fairness(srv):
    """Covers FR-25.

    Zero members: {"members": [], "mean": null, "spread": null}.
    """
    r = srv.get("/api/fairness")
    assert r.status_code == 200
    assert r.json() == {"members": [], "mean": None, "spread": None}


def test_fr24_deviation_math_three_members(srv):
    """Covers FR-24, FR-21.

    Three members, unequal done loads: mean = sum / current members,
    deviation = load - mean, spread = max - min. Loads after W02 done marks:
    Ada 5, Bo 3, Ce 1 -> mean 3.0, deviations 2.0 / 0.0 / -2.0, spread 4.0.
    """
    for name in ("Ada", "Bo", "Ce"):
        srv.add_member(name)
    srv.add_chore("Tunga", 5, 7)
    srv.add_chore("Mellans", 3, 7)
    srv.add_chore("Latt", 1, 7)

    body = srv.assign("2026-W02")
    picks = {e["chore_id"]: e["member"] for e in body["entries"]}
    # Weight-desc picks: Tunga(5)->Ada, Mellans(3)->Bo, Latt(1)->Ce.
    assert picks == {1: "Ada", 2: "Bo", 3: "Ce"}

    for cid in (1, 2, 3):
        srv.mark_done("2026-W02", cid)

    fair = srv.get("/api/fairness").json()
    assert fair["members"] == [
        {"id": 1, "name": "Ada", "load": 5, "deviation": 2.0},
        {"id": 2, "name": "Bo", "load": 3, "deviation": 0.0},
        {"id": 3, "name": "Ce", "load": 1, "deviation": -2.0},
    ]
    assert fair["mean"] == 3.0
    assert fair["spread"] == 4.0


def test_fr24_load_sums_over_all_weeks(srv):
    """Covers FR-24, FR-16, FR-18, FR-27.

    Load is the sum of done weights over ALL assigned weeks: after two
    balanced weeks with everything marked done, the rota equalises to equal
    loads, mean equals load, every deviation 0 and spread 0. Re-running the
    report twice is identical (determinism).
    """
    for name in ("Ada", "Bo", "Ce"):
        srv.add_member(name)
    for name, w, d in (("A", 5, 7), ("B", 3, 7), ("C", 1, 7)):
        srv.add_chore(name, w, d)

    w02 = srv.assign("2026-W02")
    assert [e["member"] for e in w02["entries"]] == ["Ada", "Bo", "Ce"]
    for cid in (1, 2, 3):
        srv.mark_done("2026-W02", cid)

    # W03: everyone due again (interval 1). Lowest projected first:
    # A(5) -> Ce (1), B(3) -> Bo (3), C(1) -> Ada (5).
    w03 = srv.assign("2026-W03")
    assert [e["member"] for e in w03["entries"]] == ["Ce", "Bo", "Ada"]
    for cid in (1, 2, 3):
        srv.mark_done("2026-W03", cid)

    fair = srv.get("/api/fairness").json()
    assert [m["load"] for m in fair["members"]] == [6, 6, 6]
    assert fair["mean"] == 6.0
    assert [m["deviation"] for m in fair["members"]] == [0.0, 0.0, 0.0]
    assert fair["spread"] == 0.0

    assert srv.get("/api/fairness").json() == fair
