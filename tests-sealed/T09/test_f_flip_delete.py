"""FR-4/FR-5 — delete semantics and the pinned status-flip escape hatch.

Covers acceptance #8, E3 and E9: an AVHOLDEN meeting cannot be deleted (409 —
its minutes are the association's record) and the recovery is the FULL-ROW
PUT flip back to planerad (Q1) whose punkt beslut markers SURVIVE (Q9 — they
live on the punkter, only FR-8's gate reads the meeting status); a PLANERAD
meeting deletes with 204 and leaves ZERO dangling punkter anywhere — list,
punkt-list and överblivna alike (E9, the FK reality handled not hit).
"""
from conftest import detail

_MSG_404 = "mötet finns inte"
_MSG_AVHOLLEN = "avhållet möte kan inte raderas"


def test_f01_delete_avholden_409_then_escape_hatch(motes):
    """Covers FR-5 / Q1 / Q9 / E3 / acceptance #8. DELETE of an avholden
    meeting 409s with the pinned message; the escape hatch is the status flip
    PUT avholden -> planerad — and the decided punkt's besluit marker is
    asserted to SURVIVE the flip (via the punkt list) BEFORE the delete then
    takes meeting and punkter together (204, gone everywhere)."""
    mote = motes.create_mote("2026-02-10", "Extra stämma",
                             status="avholden").json()
    punkt = motes.create_punkt(mote["id"], "Beslutad i efterhand").json()
    assert motes.beslut(mote["id"], punkt["id"],
                        "godkänd").status_code == 200

    # NOTE-2 repair (screen T09): the DECIDED punkt could never appear in
    # överblivna (selection is beslut IS NULL — acceptance #5's wording is
    # vacuous for it), so the anti-dangling pin gets real content: an OPEN
    # punkt of the same meeting IS listed before the delete, and BOTH are
    # gone after it — zero dangling rows (E9) is then actually observable.
    open_punkt = motes.create_punkt(mote["id"], "Öppen i mötet").json()
    assert [p["id"] for p in
            motes.overblivna(as_of="2026-12-01").json()["punkter"]] == \
        [open_punkt["id"]]

    blocked = motes.delete_mote(mote["id"])
    assert blocked.status_code == 409, blocked.text
    assert detail(blocked) == _MSG_AVHOLLEN, blocked.text

    flip = motes.put_mote(mote["id"], "2026-02-10", "Extra stämma",
                          "planerad")
    assert flip.status_code == 200, flip.text
    assert flip.json()["status"] == "planerad"

    # Q9: markers SURVIVE the flip-back — assert via the punkt row itself.
    row = motes.list_punkter(mote["id"]).json()["items"][0]
    assert row["id"] == punkt["id"] and row["beslut"] == "godkänd", row

    gone = motes.delete_mote(mote["id"])
    assert gone.status_code == 204, gone.text
    assert motes.get_mote(mote["id"]).status_code == 404
    ov = motes.overblivna(as_of="2026-12-01").json()
    assert ov["punkter"] == [], (
        "E9: neither the decided nor the open punkt of the deleted meeting "
        "may linger anywhere; got %r" % ov)


def test_f02_delete_planerad_leaves_zero_dangling(motes):
    """Covers FR-5 / E9 / acceptance #8 / worked example 14. A planerad
    meeting with punkter deletes 204; afterwards NOTHING of it reads: the
    meeting 404s, its punkt-list 404s (the meeting is gone) and its punkter
    appear in NEITHER överblivna (the CASCADE contract — never a 500 from the
    enforced FK). FR-5's first bullet rides along: an unknown id 404s with
    the exact detail — existence is checked before the avholden gate."""
    mote = motes.create_mote("2026-02-10", "Inställt blir det").json()
    punkt = motes.create_punkt(mote["id"], "Punkt som följer med").json()
    assert [p["id"] for p in
            motes.overblivna(as_of="2026-06-01").json()["punkter"]] == [punkt["id"]]

    unknown = motes.delete_mote(999999)
    assert unknown.status_code == 404, unknown.text
    assert detail(unknown) == _MSG_404, unknown.text

    gone = motes.delete_mote(mote["id"])
    assert gone.status_code == 204, gone.text

    assert motes.get_mote(mote["id"]).status_code == 404
    punkter = motes.list_punkter(mote["id"])
    assert punkter.status_code == 404, punkter.text
    assert detail(punkter) == _MSG_404, punkter.text

    ov = motes.overblivna(as_of="2026-06-01").json()
    assert ov["punkter"] == [], ov


def test_f03_flip_asymmetry_open_punkt_decisions_after_flip_back(motes):
    """Covers Q9/Q2 asymmetry end-to-end: after flipping avholden -> planerad
    NEW punkter still create (the write is never gated, Q2), while decisions
    on them are gated again (409) — the marker gate reads the meeting's
    CURRENT status, not history."""
    mote = motes.create_mote("2026-02-10", "Rossligt markerat",
                             status="avholden").json()
    assert motes.put_mote(mote["id"], "2026-02-10", "Rossligt markerat",
                          "planerad").status_code == 200

    late = motes.create_punkt(mote["id"], "Ny punkt efter flip")
    assert late.status_code == 201, late.text
    gated = motes.beslut(mote["id"], late.json()["id"], "godkänd")
    assert gated.status_code == 409, gated.text
    assert detail(gated) == ("beslut kan bara fattas i ett avhållet möte")
