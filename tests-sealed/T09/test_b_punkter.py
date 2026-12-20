"""FR-6 / FR-7(read) — protocol points under a meeting.

Covers punkt creation defaults (worked example 3), the CASEFOLD + TRIM name
match with the spec's exact case pair ("erik nilsson" -> "Erik Nilsson",
acceptance #4) storing the member's CANONICAL name (Q3), the unknown-ansvarig
and ambiguity 422s (E6 — duplicates via the existing member POST), the
rubrik/forfallen validation ladder, the deliberate asymmetry that punkter are
created under EITHER meeting status (Q2 — the gate is FR-8, not the write),
and the `(id)`-ascending punkt list with the meeting-scoped 404. Members are
resolved BY VALUE from the live seed (§C-6 roster pinned in conftest), never
by hardcoded ids.
"""
from conftest import detail

_MSG_MOTE_404 = "mötet finns inte"
_MSG_RUBRIK = "rubrik får inte vara tom"
_MSG_ANSVARIG = "ansvarig måste vara en befintlig medlem"
_MSG_TVEJDIG = "ansvarig är tvetydig — flera medlemmar har samma namn"
_MSG_FORFALLEN = "forfallen måste vara ett giltigt ISO-datum (YYYY-MM-DD)"


def _canonical(members, full_name):
    """Resolve the member's canonical full name BY VALUE from the live rows
    (fornamn + single space + efternamn), not from a literal in this file."""
    for m in members:
        if f"{m['fornamn']} {m['efternamn']}" == full_name:
            return f"{m['fornamn']} {m['efternamn']}"
    raise AssertionError(f"seed member {full_name!r} not on the live server")


def test_b01_punkt_defaults_null_everything(motes):
    """Covers FR-6 / worked example 3. A bare {rubrik} punkt is 201 with the
    full row and beslut/ansvarig/forfallen all null — a brand-new punkt ALWAYS
    has beslut: null (also under an avholden meeting: protocols are typed up
    AFTER the meeting, Q2's asymmetry)."""
    mote = motes.create_mote("2026-02-10", "Extra stämma").json()
    resp = motes.create_punkt(mote["id"],
                              "Granskning av överenskommelse med förvaltare")
    assert resp.status_code == 201, resp.text
    row = resp.json()
    assert set(row) == {"id", "mote_id", "rubrik", "ansvarig", "forfallen",
                        "beslut"}, row
    assert row == {"id": row["id"], "mote_id": mote["id"],
                   "rubrik": "Granskning av överenskommelse med förvaltare",
                   "ansvarig": None, "forfallen": None, "beslut": None}

    avholden = motes.create_mote("2025-12-01", "Gamla mötet",
                                 status="avholden").json()
    under_held = motes.create_punkt(avholden["id"], "Efterskrivet protokoll")
    assert under_held.status_code == 201, under_held.text
    assert under_held.json()["beslut"] is None


def test_b02_ansvarig_casefold_trim_canonical(motes, members):
    """Covers FR-6 / Q3 / worked example 2 / acceptance #4 — the spec's exact
    case pair: submitted "erik nilsson" and "  ERIK NILSSON " both match the
    case-folded seeded member and STORE the canonical `fornamn + ' ' +
    efternamn` from the DB, not the submitted casing (resolved by value)."""
    canonical = _canonical(members, "Erik Nilsson")
    mote = motes.create_mote("2026-02-10", "Extra stämma").json()

    for submitted in ("erik nilsson", "  ERIK NILSSON ", "Erik Nilsson"):
        resp = motes.create_punkt(mote["id"], f"Punkt för {submitted.strip()}",
                                  ansvarig=submitted)
        assert resp.status_code == 201, (submitted, resp.text)
        assert resp.json()["ansvarig"] == canonical, (submitted, resp.text)


def test_b03_ansvarig_unknown_member_422(motes):
    """Covers FR-6 / Q3 / worked example 15 — the write-time existence check:
    a trimmed/case-folded string matching NO member 422s the ansvarig
    message; the punkt is not created (no partial write)."""
    mote = motes.create_mote("2026-02-10", "Extra stämma").json()
    resp = motes.create_punkt(mote["id"], "Något", ansvarig="Okänd Person")
    assert resp.status_code == 422, resp.text
    assert detail(resp) == _MSG_ANSVARIG, resp.text

    items = motes.list_punkter(mote["id"]).json()["items"]
    assert items == [], "a rejected ansvarig must not create a row"


def test_b04_ansvarig_ambiguous_422(motes, api):
    """Covers FR-6 / Q3 / E6 / acceptance #4. The existing member POST accepts
    duplicate names (§C-6), so with a second "Erik Nilsson" the case-folded
    match is no longer EXACTLY ONE: both the canonical and the lowercase
    spelling answer the tvetydig message (fold BEFORE disambiguating)."""
    dup = api.post("/api/members", json={"fornamn": "Erik",
                                         "efternamn": "Nilsson",
                                         "inflyttad_date": "2024-01-01"})
    assert dup.status_code == 201, dup.text  # existing contract: dupes OK

    mote = motes.create_mote("2026-02-10", "Extra stämma").json()
    for spelling in ("Erik Nilsson", "erik nilsson"):
        resp = motes.create_punkt(mote["id"], "Tvetydig punkt",
                                  ansvarig=spelling)
        assert resp.status_code == 422, (spelling, resp.text)
        assert detail(resp) == _MSG_TVEJDIG, (spelling, resp.text)


def test_b05_rubrik_and_forfallen_legs(motes):
    """Covers FR-6 / §C-3 / E8. rubrik empty/whitespace 422s the rubrik
    message (stored value TRIMMED); forfallen must be a real calendar date
    ("2026-06-31" 422s its own message) but a forfallen EARLIER than the
    meeting's datum is legal — no cross-field rule."""
    mote = motes.create_mote("2026-02-10", "Extra stämma").json()

    for blank in ("", "   "):
        resp = motes.create_punkt(mote["id"], blank)
        assert resp.status_code == 422, (blank, resp.text)
        assert detail(resp) == _MSG_RUBRIK, (blank, resp.text)

    trimmed = motes.create_punkt(mote["id"],  "  Styrd och klätt  ")
    assert trimmed.status_code == 201, trimmed.text
    assert trimmed.json()["rubrik"] == "Styrd och klätt"

    bad = motes.create_punkt(mote["id"], "Sen punkt", forfallen="2026-06-31")
    assert bad.status_code == 422, bad.text
    assert detail(bad) == _MSG_FORFALLEN, bad.text

    early = motes.create_punkt(mote["id"], "Tidigare än mötet",
                               forfallen="2026-01-05")
    assert early.status_code == 201, early.text
    assert early.json()["forfallen"] == "2026-01-05"


def test_b06_unknown_mote_404_before_any_write(motes):
    """Covers FR-6 / §FR-1 / Q5 — FK reality must be RESPECTED, not hit:
    punkt creation under a nonexistent meeting answers the clean 404 BEFORE
    any insert (never a raw sqlite FK error / 500, never 500 under any code)."""
    resp = motes.create_punkt(999999, "Punkt utan möte")
    assert resp.status_code == 404, resp.text
    assert detail(resp) == _MSG_MOTE_404, resp.text


def test_b07_punkt_list_id_asc_and_scope_404(motes):
    """Covers FR-7 (read) / Q11. GET punkter is 200 {"items":[...]} sorted by
    id ASCENDING (insertion = protocol order); the punkter list of an unknown
    meeting 404s with the meeting message (only real ROWS 404, Q6)."""
    mote = motes.create_mote("2026-02-10", "Extra stämma").json()
    first = motes.create_punkt(mote["id"], "Punkt ett").json()
    second = motes.create_punkt(mote["id"], "Punkt två").json()
    third = motes.create_punkt(mote["id"], "Punkt tre").json()

    resp = motes.list_punkter(mote["id"])
    assert resp.status_code == 200, resp.text
    ids = [p["id"] for p in resp.json()["items"]]
    assert ids == [first["id"], second["id"], third["id"]], ids

    missing = motes.list_punkter(999999)
    assert missing.status_code == 404, missing.text
    assert detail(missing) == _MSG_MOTE_404, missing.text


def test_b08_punkt_validation_order_first_failure(motes):
    """Covers FR-6's "Validation, in this order" with COMBINED-invalid
    requests (screen FIX-3): b02/b03/b05 only ever send one invalid field,
    so a swapped ladder survives them. The meeting 404 answers BEFORE the
    422 ladder (FR-6's first sentence + §C-5/Q5: the endpoint 404s before
    the write); then rubrik BEFORE ansvarig BEFORE forfallen: bad rubrik +
    bad ansvarig answers the rubrik message; bad ansvarig + bad forfallen
    answers the ansvarig message. Rejected requests create no row (b03's
    no-partial-write discipline, same endpoint)."""
    everything_wrong = motes.create_punkt(999999, "", ansvarig="Okänd Person",
                                          forfallen="2026-13-01")
    assert everything_wrong.status_code == 404, everything_wrong.text
    assert detail(everything_wrong) == _MSG_MOTE_404, everything_wrong.text

    mote = motes.create_mote("2026-02-10", "Extra stämma").json()

    rubrik_before_ansvarig = motes.create_punkt(mote["id"], "",
                                                ansvarig="Okänd Person")
    assert rubrik_before_ansvarig.status_code == 422, rubrik_before_ansvarig.text
    assert detail(rubrik_before_ansvarig) == _MSG_RUBRIK, rubrik_before_ansvarig.text

    ansvarig_before_forfallen = motes.create_punkt(mote["id"], "Hyfsad rubrik",
                                                   ansvarig="Okänd Person",
                                                   forfallen="2026-06-31")
    assert ansvarig_before_forfallen.status_code == 422, ansvarig_before_forfallen.text
    assert detail(ansvarig_before_forfallen) == _MSG_ANSVARIG, ansvarig_before_forfallen.text

    assert motes.list_punkter(mote["id"]).json()["items"] == []
