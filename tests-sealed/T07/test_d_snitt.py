"""T07 P-legs: means, the worked example, the half-up trap, ranking, cascade recompute.

Cites: FR-13, FR-20..FR-25, EB-1, EB-2, EB-3, EB-6, Q2, Q3.
Every mean is asserted as the exact wire token (FR-21) — never as a float.
"""

import re

from conftest import json_of, mean_str, mean_tokens

SNITT_KEYS = {"elev_id", "name", "mean", "total_hp", "passed_count", "all_passed"}
RANK_KEYS = {"rank", "elev_id", "name", "mean", "total_hp", "passed_count", "all_passed"}


def test_p21_worked_example_snitt(srv, worked):
    """Spec derivation table: every pupil's snitt view with exact mean tokens, total_hp, passed_count, all_passed."""
    expected = {
        # id: (name, mean token, total_hp, passed_count, all_passed)
        1: ("Alice", "19.00", 8, 3, True),    # N=152 T=8 → 152/8 = 19.0000 (EB-3 pin)
        2: ("Bo", "11.56", 9, 2, False),      # N=104 T=9 → 11.5555… → "11.56"
        3: ("Stina", "0.00", 8, 0, False),    # all F → "0.00", never null (EB-2)
        4: ("David", "1.63", 16, 2, False),   # N=26 T=16 → 1.625 → half-UP → "1.63" (EB-3)
        5: ("Elin", None, 0, 0, False),       # no rows → JSON null (EB-1)
    }
    for elev_id, (name, mean, total_hp, passed_count, all_passed) in expected.items():
        r = srv.get("/api/elev/{}/snitt".format(elev_id))
        assert r.status_code == 200, "snitt {} got {}".format(elev_id, r.status_code)
        body = json_of(r)
        assert set(body) == SNITT_KEYS, "FR-23 view keys for {}: {!r}".format(elev_id, list(body))
        assert body["elev_id"] == elev_id and body["name"] == name, "{!r}".format(body)
        assert mean_str(body) == mean, \
            "FR-20/21: mean of {} must serialize exactly {!r}, got {!r}".format(elev_id, mean, body["mean"])
        assert body["total_hp"] == total_hp and body["passed_count"] == passed_count \
            and body["all_passed"] is all_passed, "{!r}".format(body)


def test_p22_david_half_up_leg(srv, worked):
    """EB-3 (the planted-defect trap): N=26, T=16 → exact quotient 1.625; the wire token is exactly "1.63". A half-even/banker's implementation prints "1.62" and fails here."""
    r = srv.get("/api/elev/4/snitt")
    text = r.content.decode("utf-8")
    m = re.search(r'"mean"\s*:\s*([0-9][0-9.]*)', text)
    assert m is not None, "FR-21: mean number token not found in {!r}".format(text)
    assert m.group(1) == "1.63", \
        "EB-3: half-up on the exact quotient 26/16=1.625 must print 1.63, got {} (half-even would)".format(m.group(1))
    assert "1.62" not in text, "EB-3: banker's rounding leaked into the body: {!r}".format(text)


def test_p23_all_missing_null_and_excluded(srv, worked):
    """FR-20/FR-21/FR-25 + EB-1/Q2: Elin (no rows) → mean JSON null (never "null" string, never 0) and she never appears in the ranking."""
    r = srv.get("/api/elev/5/snitt")
    assert mean_tokens(r) == ["null"], \
        "EB-9: mean must serialize as the JSON value null, got {!r}".format(mean_tokens(r))
    assert b'"null"' not in r.content, "EB-9: the string \"null\" is not the contract: {!r}".format(r.content)
    body = json_of(r)
    assert body["mean"] is None and body["total_hp"] == 0, "EB-1: {!r}".format(body)

    ranking = json_of(srv.get("/api/ranking"))["ranking"]
    assert all(e["elev_id"] != 5 for e in ranking), "FR-25: a mean-null pupil never appears in the ranking: {!r}".format(ranking)


def test_p24_all_f_zero_token_bottom_included(srv, worked):
    """EB-2 + FR-25: Stina's all-F mean is the token "0.00" (not null) and she IS in the ranking, at the bottom."""
    body = json_of(srv.get("/api/elev/3/snitt"))
    assert mean_str(body) == "0.00", "EB-2: all-F mean must print exactly \"0.00\": {!r}".format(body)
    assert body["total_hp"] == 8 and body["passed_count"] == 0 and body["all_passed"] is False

    ranking = json_of(srv.get("/api/ranking"))["ranking"]
    assert ranking[-1]["elev_id"] == 3, "EB-2: the all-F pupil ranks at the bottom: {!r}".format(ranking)
    assert mean_str(ranking[-1]) == "0.00"


def test_p25_ranking_after_seed(srv, worked):
    """FR-24/FR-25: full ranking body — order by exact quotient 19.0000 > 11.5555… > 1.625 > 0.0000, consecutive ranks, exact mean tokens, exact entry keys."""
    body = json_of(srv.get("/api/ranking"))
    assert set(body) == {"ranking"}, "FR-24 top-level keys: {!r}".format(list(body))
    ranking = body["ranking"]
    expected = [
        (1, 1, "Alice", "19.00", 8, 3, True),
        (2, 2, "Bo", "11.56", 9, 2, False),
        (3, 4, "David", "1.63", 16, 2, False),
        (4, 3, "Stina", "0.00", 8, 0, False),
    ]
    assert len(ranking) == 4, "FR-25: exactly the four graded pupils: {!r}".format(ranking)
    for entry, (rank, elev_id, name, mean, total_hp, passed_count, all_passed) in zip(ranking, expected):
        assert set(entry) == RANK_KEYS, "FR-24 entry keys: {!r}".format(list(entry))
        assert entry["rank"] == rank and entry["elev_id"] == elev_id and entry["name"] == name, \
            "FR-24 ordering at rank {}: {!r}".format(rank, entry)
        assert mean_str(entry) == mean, "FR-21: rank {} mean token must be {!r}: {!r}".format(rank, mean, entry)
        assert entry["total_hp"] == total_hp and entry["passed_count"] == passed_count \
            and entry["all_passed"] is all_passed, "{!r}".format(entry)
    assert mean_tokens(srv.get("/api/ranking")) == ["19.00", "11.56", "1.63", "0.00"], \
        "FR-21: every ranking mean prints with exactly two decimals"


def test_p26_cascade_subject_delete_recompute(srv, worked):
    """EB-6: DELETE /api/amne/1 with the seeded data — Bo → "17.33", Alice → "18.40", Stina "0.00" hp 5, David "1.63" unchanged; ranking recomputes immediately."""
    r = srv.delete("/api/amne/1")  # Matte
    assert r.status_code == 204

    bo = json_of(srv.get("/api/elev/2/snitt"))
    assert mean_str(bo) == "17.33" and bo["total_hp"] == 6, \
        "EB-6: Bo N=104 T=6 → 17.333… → \"17.33\": {!r}".format(bo)
    assert bo["passed_count"] == 2 and bo["all_passed"] is True, \
        "Q6: Bo's F row is gone; the remaining C and A are both godkända: {!r}".format(bo)
    alice = json_of(srv.get("/api/elev/1/snitt"))
    assert mean_str(alice) == "18.40" and alice["total_hp"] == 5, "EB-6: Alice → \"18.40\": {!r}".format(alice)
    stina = json_of(srv.get("/api/elev/3/snitt"))
    assert mean_str(stina) == "0.00" and stina["total_hp"] == 5, "EB-6: Stina \"0.00\" hp 5: {!r}".format(stina)
    david = json_of(srv.get("/api/elev/4/snitt"))
    assert mean_str(david) == "1.63" and david["total_hp"] == 16, "EB-6: David unchanged: {!r}".format(david)

    ranking = json_of(srv.get("/api/ranking"))["ranking"]
    assert [(e["rank"], e["elev_id"]) for e in ranking] == [(1, 1), (2, 2), (3, 4), (4, 3)], \
        "EB-6: ranking order becomes Alice, Bo, David, Stina: {!r}".format(ranking)
    assert mean_tokens(srv.get("/api/ranking")) == ["18.40", "17.33", "1.63", "0.00"], \
        "EB-6: recomputed ranking means: {!r}".format(mean_tokens(srv.get("/api/ranking")))
