"""FR-5 — POST /api/laddning/sessions: the Worked example is the core leg.

Both half-even ties of the Worked example are asserted with the spec's pinned
values: 0.75 × 2.50 = 1.875 → 1.88 AND 1.25 × 2.50 = 3.125 → 3.12 — a half-up
implementation answers 3.13 and FAILS (spec §Worked example, clarifications
§Avrundning: Python's built-in round = half-to-even, contractual).

Validation order is contractual (FR-5 steps 1–5, first failure wins): shape
422 → stolpe 404 → enhet 404 → backwards 400 → overlap 409. Half-open legs
[E1/E2]: touching endpoints never conflict; overlap is per-stolpe; every 409
has zero side effects.
"""
from conftest import (
    MSG_BACKWARDS,
    MSG_ENHET_404,
    MSG_IDS,
    MSG_KWH,
    MSG_OVERLAP,
    MSG_SLUT,
    MSG_STOLPE_404,
    MSG_START,
)

_SESSION_KEYS = {"id", "stolpe_id", "stolpe_nummer", "enhet_id", "beteckning",
                 "start", "slut", "forbrugt_kwh", "beraknad_kostnad"}


def test_fr5_worked_example_costs_and_adjacency(lad):
    """Covers FR-5 / FR-2 / acceptance #3 + E1 + FR-6 GET order: the three
    Worked-example sessions create 201 with beraknad_kostnad EXACTLY 1.88 /
    30.0 / 3.12 at the default "2.50" (S2's start == S1's slut is the
    adjacency leg — 201, not 409); the session object carries the exact nine
    keys with stolpe_nummer/beteckning resolved and forbrugt_kwh echoed
    byte-exact; GET sessions orders (start, id) ascending incl. a same-start
    tie on a DIFFERENT stolpe (overlap is per-stolpe, E1)."""
    sc = lad.worked_scenario()
    s1, s2, s3 = sc["sessions"]

    # --- THE money contract: both exact ties, half-to-even ---
    assert s1["beraknad_kostnad"] == 1.88, s1  # 1.875 -> even 8 (up)
    assert s2["beraknad_kostnad"] == 30.0, s2   # exact
    assert s3["beraknad_kostnad"] == 3.12, s3   # 3.125 -> even 12 (DOWN; half-up gives 3.13)
    assert isinstance(s1["beraknad_kostnad"], float), s1  # JSON number posture

    # --- session object shape (FR-5) ---
    assert set(s1.keys()) == _SESSION_KEYS, s1
    assert s1["stolpe_nummer"] == "P1" and s1["beteckning"] == "1/1", s1
    assert s3["stolpe_nummer"] == "P2" and s3["beteckning"] == "1/2", s3
    # forbrugt_kwh echoed byte-identically (two-decimal string, FR-2)
    assert s1["forbrugt_kwh"] == "0.75" and s2["forbrugt_kwh"] == "12.00" \
        and s3["forbrugt_kwh"] == "1.25", (s1, s2, s3)

    # --- adjacency leg: S2 (20:00) == S1 slut, same stolpe → 201 not 409 (E1) ---
    assert s2["start"] == "2026-02-01T20:00" == s1["slut"]

    # --- GET order (start, id) asc incl. same-start tie on another stolpe ---
    s4 = lad.session_create(2, 1, "2026-02-01T18:00", "2026-02-01T19:30", "1.00")
    assert s4.status_code == 201, s4.text  # same window as S1 but ANOTHER stolpe
    items = lad.sessions_get().json()["items"]
    assert [it["id"] for it in items] == [s1["id"], s4.json()["id"],
                                          s2["id"], s3["id"]], items


def test_fr5_overlap_conflicts_409_byte_exact_zero_side_effects(lad):
    """Covers FR-5 step 5 / E2 / acceptance #4: identical duplicate, candidate
    fully inside and candidate fully containing a stored session all answer 409
    {"detail": "laddstolpen är upptagen under den tidsperioden"} byte-exact, and
    the session list is byte-identical afterwards (a 409 has zero side effects)."""
    lad.worked_scenario()
    sessions_before = lad.sessions_get().text

    legs = (
        ("identical duplicate of S1", 1, 1, "2026-02-01T18:00", "2026-02-01T20:00"),
        ("fully inside S2", 1, 1, "2026-02-01T22:00", "2026-02-02T02:00"),
        ("fully containing S2", 1, 1, "2026-02-01T19:00", "2026-02-02T23:00"),
        ("acceptance-leg-4 partial 19:00–21:00", 1, 1, "2026-02-01T19:00", "2026-02-01T21:00"),
    )
    for note, stolpe, enhet, start, slut in legs:
        resp = lad.session_create(stolpe, enhet, start, slut, "5.00")
        assert resp.status_code == 409, (note, resp.status_code, resp.text)
        assert resp.json() == {"detail": MSG_OVERLAP}, (note, resp.text)

    assert lad.sessions_get().text == sessions_before  # zero side effects


def test_fr5_shape_422_messages_key_order(lad):
    """Covers FR-5 step 1: malformed shapes answer the per-key 422 messages
    with checks running in the listed KEY ORDER (ids, start, slut, kwh — the
    first failing key's message answers): non-int/bool ids, malformed start
    (incl. the real-calendar-date rule 2026-02-30 and hour 24:00 — acceptance
    #4), malformed slut, and kWh failing the FR-2 shape ("12.0", "4,00", a
    JSON number, "-1.00" — no sign exists in the pattern, E3)."""
    assert lad.stolpe_create("P1", None).status_code == 201

    def body(**over):
        base = {"stolpe_id": 1, "enhet_id": 1, "start": "2026-03-01T10:00",
                "slut": "2026-03-01T12:00", "forbrugt_kwh": "1.00"}
        base.update(over)
        return base

    for bad_ids in ({"stolpe_id": "1"}, {"stolpe_id": True}, {"enhet_id": 1.5},
                    {"enhet_id": None}, {"stolpe_id": None}, {"enhet_id": "x"}):
        resp = lad.session_post(body(**bad_ids))
        assert resp.status_code == 422, (bad_ids, resp.status_code, resp.text)
        assert resp.json() == {"detail": MSG_IDS}, (bad_ids, resp.text)

    for bad_start in ("2026-02-30T10:00", "2026-02-01T24:00", "2026-2-01T10:00",
                      "2026-02-01T10", "2026-13-01T10:00", "20260201T1000"):
        resp = lad.session_post(body(start=bad_start))
        assert resp.status_code == 422, (bad_start, resp.status_code, resp.text)
        assert resp.json() == {"detail": MSG_START}, (bad_start, resp.text)

    for bad_slut in ("2026-02-31T10:00", "2026-03-01T12:60", "2026-03-01T12"):
        resp = lad.session_post(body(slut=bad_slut))
        assert resp.status_code == 422, (bad_slut, resp.status_code, resp.text)
        assert resp.json() == {"detail": MSG_SLUT}, (bad_slut, resp.text)

    for bad_kwh in ("12.0", "4,00", 5.0, 5, "-1.00", "", "1.000", ".50"):
        resp = lad.session_post(body(forbrugt_kwh=bad_kwh))
        assert resp.status_code == 422, (bad_kwh, resp.status_code, resp.text)
        assert resp.json() == {"detail": MSG_KWH}, (bad_kwh, resp.text)

    # key order: both start AND slut malformed → the START message answers
    both = lad.session_post(body(start="nope", slut="nope", forbrugt_kwh="x"))
    assert both.status_code == 422, both.text
    assert both.json() == {"detail": MSG_START}, both.text

    # a missing required key is a shape failure (all five keys required)
    incomplete = lad.session_post({"stolpe_id": 1, "start": "2026-03-01T10:00",
                                   "slut": "2026-03-01T12:00", "forbrugt_kwh": "1.00"})
    assert incomplete.status_code == 422, incomplete.text
    assert incomplete.json() == {"detail": MSG_IDS}, incomplete.text
    assert lad.sessions_get().json() == {"items": []}  # nothing stored


def test_fr5_backwards_400_and_precedence(lad):
    """Covers FR-5 steps 1 vs 4 vs 5 (first-failure-wins order): the well-formed
    backwards candidate 18:00→17:00 is 400 {"detail": "slut får inte ligga före
    start"} (acceptance #4) — NOT 422; a backwards candidate that would ALSO
    overlap a stored session still answers the 400 (step 4 precedes step 5);
    a backwards candidate whose shape is ALSO wrong answers the shape 422
    (step 1 precedes step 4)."""
    lad.worked_scenario()

    resp = lad.session_create(1, 1, "2026-02-01T18:00", "2026-02-01T17:00", "1.00")
    assert resp.status_code == 400, (resp.status_code, resp.text)
    assert resp.json() == {"detail": MSG_BACKWARDS}, resp.text

    # backwards AND (if the interval were normalized) overlapping a stored
    # session — the 400 of step 4 still answers because step 5 never runs
    # (first failure wins, FR-5 order is contractual)
    both = lad.session_create(1, 1, "2026-02-02T06:30", "2026-02-01T19:00", "1.00")
    assert both.status_code == 400, (both.status_code, both.text)
    assert both.json() == {"detail": MSG_BACKWARDS}, both.text

    # backwards AND malformed kWh → the shape 422 wins over the 400
    shape_wins = lad.session_create(1, 1, "2026-02-01T18:00",
                                    "2026-02-01T17:00", "12.0")
    assert shape_wins.status_code == 422, (shape_wins.status_code, shape_wins.text)
    assert shape_wins.json() == {"detail": MSG_KWH}, shape_wins.text


def test_fr5_unknown_referents_404_and_precedence(lad):
    """Covers FR-5 steps 2–3 + acceptance #4: unknown stolpe_id → 404
    {"detail": "laddstolpe finns inte"} and unknown enhet_id → 404
    {"detail": "enheten finns inte"} (clarifications §Okänd enhet — missing
    referent is 404); the stolpe check precedes the enhet check; shape 422
    precedes BOTH 404s."""
    assert lad.stolpe_create("P1", None).status_code == 201

    resp = lad.session_create(99, 99, "2026-03-01T10:00", "2026-03-01T11:00", "1.00")
    assert resp.status_code == 404, (resp.status_code, resp.text)
    assert resp.json() == {"detail": MSG_STOLPE_404}, resp.text

    resp = lad.session_create(1, 99, "2026-03-01T10:00", "2026-03-01T11:00", "1.00")
    assert resp.status_code == 404, (resp.status_code, resp.text)
    assert resp.json() == {"detail": MSG_ENHET_404}, resp.text

    # shape (step 1) beats the 404s (steps 2–3): unknown stolpe + bad kWh
    resp = lad.session_create(99, 1, "2026-03-01T10:00", "2026-03-01T11:00", "12")
    assert resp.status_code == 422, (resp.status_code, resp.text)
    assert resp.json() == {"detail": MSG_KWH}, resp.text

    assert lad.sessions_get().json() == {"items": []}  # zero side effects


def test_fr5_zero_kwh_and_zero_length_sessions(lad):
    """Covers FR-5 step 4 pin + E3 + clarifications §kWh=0: forbrugt_kwh
    "0.00" is a LEGAL session (201, beraknad_kostnad 0.0 — the count matters,
    not just the sum); start == slut (zero-length) is legal (201); a candidate
    merely TOUCHING a zero-length stored session at its point does not conflict
    (E2 half-open)."""
    assert lad.stolpe_create("P1", None).status_code == 201

    zero = lad.session_create(1, 1, "2026-03-01T10:00", "2026-03-01T10:00", "0.00")
    assert zero.status_code == 201, (zero.status_code, zero.text)
    body = zero.json()
    assert body["forbrugt_kwh"] == "0.00", body
    assert body["beraknad_kostnad"] == 0.0, body  # 0.00 × 2.50 = 0.0

    # touching the zero-length session's point on either side: 201, not 409
    before = lad.session_create(1, 1, "2026-03-01T09:00", "2026-03-01T10:00", "1.00")
    assert before.status_code == 201, before.text
    after = lad.session_create(1, 1, "2026-03-01T10:00", "2026-03-01T11:00", "1.00")
    # NOTE: the two neighbors above already occupy (09:00–10:00] and (10:00–11:00)
    # against EACH OTHER? No: [09:00,10:00) vs [10:00,11:00) merely touch — legal.
    assert after.status_code == 201, after.text

    # the zero-length session itself conflicts with a candidate that STRADDLES it
    straddle = lad.session_create(1, 1, "2026-03-01T09:30", "2026-03-01T10:30", "1.00")
    assert straddle.status_code == 409, straddle.text
    assert straddle.json() == {"detail": MSG_OVERLAP}, straddle.text
