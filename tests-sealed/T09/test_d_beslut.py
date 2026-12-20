"""FR-8 — the decision marker: set ONCE, only under a HELD meeting.

Covers acceptance #6 and the worked example 5–9: the order of operations is
pinned (mark avholden FIRST, Q2/E2 — a decision for a meeting the register
still claims has not happened answers 409), the marker is ONE-WAY (re-decide
409, never silent idempotence, E4), the enum accepts only the exact UTF-8
spellings ("forkastad" without the ö is NOT accepted, acceptance #6), and the
two 404 messages resolve meeting-vs-punkt correctly (§FR-8 resolution order;
the suite only combines pins the spec resolves, Q10).
"""
from conftest import detail

_MSG_MOTE_404 = "mötet finns inte"
_MSG_PUNKT_404 = "punkten finns inte"
_MSG_BESLUT = "beslut måste vara godkänd eller förkastad"
_MSG_PLANERAD = "beslut kan bara fattas i ett avhållet möte"
_MSG_ALREADY = "punkten är redan beslutad"


def _avholden_with_punkt(motes):
    mote = motes.create_mote("2026-02-10", "Extra stämma",
                             status="avholden").json()
    punkt = motes.create_punkt(mote["id"], "Punkt under avhållet").json()
    return mote, punkt


def test_d01_beslut_on_planerad_meeting_409(motes):
    """Covers FR-8 / Q2 / E2 / worked example 5 / acceptance #6. A decision
    on a punkt of a PLANNAD meeting answers 409 with the pinned message and
    leaves the punkt undecided."""
    mote = motes.create_mote("2026-02-10", "Extra stämma").json()
    punkt = motes.create_punkt(mote["id"], "Byte av porttelefon").json()

    resp = motes.beslut(mote["id"], punkt["id"], "godkänd")
    assert resp.status_code == 409, resp.text
    assert detail(resp) == _MSG_PLANERAD, resp.text

    row = motes.list_punkter(mote["id"]).json()["items"][0]
    assert row["beslut"] is None, row


def test_d02_beslut_ok_after_marking_avholden(motes):
    """Covers FR-8 / worked example 6–8. After the PUT flip to avholden both
    spellings 200, return the updated punkt row with the new beslut, and the
    decision persists into the list read."""
    mote = motes.create_mote("2026-02-10", "Extra stämma").json()
    p1 = motes.create_punkt(mote["id"], "Punkt ett").json()
    p2 = motes.create_punkt(mote["id"], "Punkt två").json()
    assert motes.put_mote(mote["id"], "2026-02-10", "Extra stämma",
                          "avholden").status_code == 200

    r1 = motes.beslut(mote["id"], p1["id"], "godkänd")
    assert r1.status_code == 200, r1.text
    assert r1.json()["beslut"] == "godkänd"
    r2 = motes.beslut(mote["id"], p2["id"], "förkastad")
    assert r2.status_code == 200, r2.text
    assert r2.json()["beslut"] == "förkastad"

    rows = {p["id"]: p for p in motes.list_punkter(mote["id"]).json()["items"]}
    assert rows[p1["id"]]["beslut"] == "godkänd"
    assert rows[p2["id"]]["beslut"] == "förkastad"


def test_d03_redecision_409_never_idempotent(motes):
    """Covers FR-8 / E4 / Q8 / worked example 9. A punkt that already has a
    beslut answers 409 with the "redan beslutad" message for ANY value — the
    marker is one-way and re-deciding is never silent idempotence; the stored
    value is unchanged by the attempt."""
    mote, punkt = _avholden_with_punkt(motes)
    assert motes.beslut(mote["id"], punkt["id"], "godkänd").status_code == 200

    for attempt in ("förkastad", "godkänd"):  # both flip AND no-op flip
        resp = motes.beslut(mote["id"], punkt["id"], attempt)
        assert resp.status_code == 409, (attempt, resp.text)
        assert detail(resp) == _MSG_ALREADY, (attempt, resp.text)

    row = motes.list_punkter(mote["id"]).json()["items"][0]
    assert row["beslut"] == "godkänd", row


def test_d04_beslut_enum_exact_utf8_spellings(motes):
    """Covers FR-8 / acceptance #6. Only the exact strings "godkänd" and
    "förkastad" are accepted: the ascii spelling "forkastad" (no ö) and a
    capitalized variant answer the beslut 422 — under an AVHOLDEN meeting so
    no other gate can swallow the enum leg (Q10 pinning discipline)."""
    mote, punkt = _avholden_with_punkt(motes)

    for bad in ("forkastad", "Godkänd", "avgjord", ""):
        resp = motes.beslut(mote["id"], punkt["id"], bad)
        assert resp.status_code == 422, (bad, resp.text)
        assert detail(resp) == _MSG_BESLUT, (bad, resp.text)

    assert motes.list_punkter(mote["id"]).json()["items"][0]["beslut"] is None


def test_d05_beslut_404_resolution(motes):
    """Covers FR-8 / acceptance #6. The two 404 messages resolve correctly and
    in the spec's order: unknown meeting -> "mötet finns inte"; punkt unknown
    under an existing meeting OR a scoped mismatch (punkt exists but under a
    DIFFERENT meeting) -> "punkten finns inte"."""
    held = motes.create_mote("2026-02-10", "Hållet", status="avholden").json()
    other = motes.create_mote("2026-03-10", "Annat", status="avholden").json()
    punkt = motes.create_punkt(held["id"], "Hör till första").json()

    r_meeting = motes.beslut(999999, punkt["id"], "godkänd")
    assert r_meeting.status_code == 404, r_meeting.text
    assert detail(r_meeting) == _MSG_MOTE_404, r_meeting.text

    r_unknown_punkt = motes.beslut(held["id"], 999999, "godkänd")
    assert r_unknown_punkt.status_code == 404, r_unknown_punkt.text
    assert detail(r_unknown_punkt) == _MSG_PUNKT_404, r_unknown_punkt.text

    r_mismatch = motes.beslut(other["id"], punkt["id"], "godkänd")
    assert r_mismatch.status_code == 404, r_mismatch.text
    assert detail(r_mismatch) == _MSG_PUNKT_404, r_mismatch.text


def test_d06_resolution_order_combos(motes):
    """Covers FR-8's pinned RESOLUTION ORDER (screen FIX-4): the spec fixes
    meeting-404 → punkt-404 → enum-422 → planerad-409 → redan-beslutad-409,
    and the single-gate legs (d01/d03/d04/d05) cannot SEE a swap. Combined
    triggers: (a) unknown punkt + bad enum → the punkt 404 (punkt gate
    BEFORE the enum); (b) PLANERAD meeting + bad enum → the enum 422 (enum
    BEFORE the status gate — d01 only ever uses a valid enum, d04 only ever
    a held meeting); (c) already-decided punkt + bad enum → the enum 422
    (enum BEFORE redan-beslutad); (d) already-decided punkt under a meeting
    flipped BACK to planerad (Q9 escape hatch) → the planerad 409 (status
    gate BEFORE redan-beslutad)."""
    held = motes.create_mote("2026-02-10", "Hållet", status="avholden").json()

    # (a) punkt gate precedes the enum gate
    a = motes.beslut(held["id"], 999999, "avgjord")
    assert a.status_code == 404, a.text
    assert detail(a) == _MSG_PUNKT_404, a.text

    # (b) the enum gate precedes the planerad status gate
    plan = motes.create_mote("2026-03-01", "Planerad").json()
    p_open = motes.create_punkt(plan["id"], "Öppen punkt").json()
    b = motes.beslut(plan["id"], p_open["id"], "avgjord")
    assert b.status_code == 422, b.text
    assert detail(b) == _MSG_BESLUT, b.text
    assert motes.list_punkter(plan["id"]).json()["items"][0]["beslut"] is None

    # (c) the enum gate precedes the redan-beslutad gate
    punkt = motes.create_punkt(held["id"], "Blir besluten").json()
    assert motes.beslut(held["id"], punkt["id"], "godkänd").status_code == 200
    c = motes.beslut(held["id"], punkt["id"], "avgjord")
    assert c.status_code == 422, c.text
    assert detail(c) == _MSG_BESLUT, c.text

    # (d) the status gate precedes the redan-beslutad gate: mark avholden,
    # decide, flip the meeting BACK (markers survive, Q9), re-decide — the
    # CURRENT meeting status answers first, the planerad 409, not redan.
    assert motes.put_mote(plan["id"], "2026-03-01", "Planerad",
                          "avholden").status_code == 200
    assert motes.beslut(plan["id"], p_open["id"],
                        "förkastad").status_code == 200
    assert motes.put_mote(plan["id"], "2026-03-01", "Planerad",
                          "planerad").status_code == 200
    d = motes.beslut(plan["id"], p_open["id"], "godkänd")
    assert d.status_code == 409, d.text
    assert detail(d) == _MSG_PLANERAD, d.text
