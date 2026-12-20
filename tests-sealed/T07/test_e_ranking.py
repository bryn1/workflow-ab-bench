"""T07 P-legs: ranking order keys — exact quotients and code-point tie-breaks.

Cites: FR-24, EB-4, Q3, Q5.
Fresh databases per leg (spec: the tie example is an independent scenario).
"""

from conftest import json_of, mean_str, mean_tokens


def test_p27_tie_codepoint_alva_ake(srv):
    """EB-4 + Q5: exact tie 12.00 = 12.00 → raw stored name by Unicode code point: 'A' U+0041 < 'Å' U+00C5 → "Alva" ranks above "Åke" (NOT Swedish collation)."""
    a1 = srv.add_pupil("Alva")
    a2 = srv.add_pupil("Åke")
    assert a1["id"] == 1 and a2["id"] == 2
    s1 = srv.add_subject("Matte", 3)
    s2 = srv.add_subject("Musik", 6)
    srv.add_grade(a1["id"], s1["id"], "E")  # 12.0 × 3 = 36 / 3 = 12.0 exactly
    srv.add_grade(a2["id"], s2["id"], "E")  # 12.0 × 6 = 72 / 6 = 12.0 exactly

    ranking = json_of(srv.get("/api/ranking"))["ranking"]
    assert [(e["rank"], e["name"]) for e in ranking] == [(1, "Alva"), (2, "Åke")], \
        "EB-4: code-point tie-break must put Alva above Åke: {!r}".format(ranking)
    assert mean_tokens(srv.get("/api/ranking")) == ["12.00", "12.00"]


def test_p28_tie_codepoint_zoe_ada(srv):
    """EB-4 + Q5/Q8: exact tie → code point over the raw string, case-SENSITIVE: 'Z' U+005A < 'a' U+0061, so "Zoe" ranks above "ada"."""
    z = srv.add_pupil("Zoe")
    a = srv.add_pupil("ada")
    s = srv.add_subject("Musik", 2)
    srv.add_grade(z["id"], s["id"], "E")  # 12×2/2 = 12.0 exactly
    srv.add_grade(a["id"], s["id"], "E")  # 12.0 exactly

    ranking = json_of(srv.get("/api/ranking"))["ranking"]
    assert [(e["rank"], e["name"]) for e in ranking] == [(1, "Zoe"), (2, "ada")], \
        "EB-4: case-sensitive code-point order, not locale, not case-folded: {!r}".format(ranking)
    assert mean_str(ranking[0]) == "12.00" and mean_str(ranking[1]) == "12.00"


def test_p29_exact_quotient_orders_above_displayed_mean(srv):
    """FR-24: the primary key is the EXACT unrounded quotient, the printed mean is display only. Zoe 26/16 = 1.625 and ada 44/27 = 1.6296… both print "1.63"; ada's exact quotient is larger, so ada must rank 1 despite the code-point order of the names."""
    for name in ("Zoe", "ada"):
        srv.add_pupil(name)
    hp = [1, 1, 6, 6, 2, 6, 6]  # subjects 1..7
    for i, w in enumerate(hp, 1):
        srv.add_subject("Ämne{}".format(i), w)
    # Zoe: E@1 12.0, D@1 14.0, F@6, F@6, F@2 → N=26, T=16 → 1.625 → "1.63"
    srv.add_grade(1, 1, "E")
    srv.add_grade(1, 2, "D")
    srv.add_grade(1, 3, "F")
    srv.add_grade(1, 4, "F")
    srv.add_grade(1, 5, "F")
    # ada: A on subj 1 (hp 1) 20.0, E on subj 5 (hp 2) 24.0, F on subj 3/4/6/7 (hp 6,6,6,6) → N=44, T=27 → 1.6296… → "1.63"
    srv.add_grade(2, 1, "A")
    srv.add_grade(2, 5, "E")
    srv.add_grade(2, 3, "F")
    srv.add_grade(2, 4, "F")
    srv.add_grade(2, 6, "F")
    srv.add_grade(2, 7, "F")

    assert mean_str(json_of(srv.get("/api/elev/1/snitt"))) == "1.63", "Zoe 26/16 exact half must print 1.63"
    assert mean_str(json_of(srv.get("/api/elev/2/snitt"))) == "1.63", "ada 44/27 must print 1.63 too"
    ranking = json_of(srv.get("/api/ranking"))["ranking"]
    assert [(e["rank"], e["name"]) for e in ranking] == [(1, "ada"), (2, "Zoe")], \
        "FR-24: equal displayed means must NOT be settled by name — ada 1.6296… > Zoe 1.625 exactly: {!r}".format(ranking)
    assert mean_tokens(srv.get("/api/ranking")) == ["1.63", "1.63"]
