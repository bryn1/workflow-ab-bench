"""T08 articles: FR-5, FR-6, FR-7, FR-8, FR-9 (+ factory-empty FR-6/FR-24/FR-25).

Money rule irrelevant here; ids, name-equivalence and 400-validation legs.
"""


def test_factory_empty_reads(srv):
    """FR-6, FR-24, FR-25 seed hook: [] on articles, shipments and larm."""
    for path in ("/api/articles", "/api/shipments", "/api/larm"):
        r = srv.get(path)
        assert r.status_code == 200, path
        assert r.json() == [], "{} must be [] on a factory-empty service, got {!r}".format(path, r.text)


def test_create_articles_shape_and_ids(srv):
    """FR-5 + FR-6: 201 echo {id,namn,lowlarm_antal}; ids 1,2,...; list ascending."""
    r1 = srv.post("/api/articles", json={"namn": "Kanelbulle", "lowlarm_antal": 30})
    assert r1.status_code == 201
    assert r1.json() == {"id": 1, "namn": "Kanelbulle", "lowlarm_antal": 30}
    r2 = srv.post("/api/articles", json={"namn": "Kardemummabulle", "lowlarm_antal": 0})
    assert r2.status_code == 201
    assert r2.json() == {"id": 2, "namn": "Kardemummabulle", "lowlarm_antal": 0}
    lst = srv.get("/api/articles")
    assert lst.status_code == 200
    assert lst.json() == [
        {"id": 1, "namn": "Kanelbulle", "lowlarm_antal": 30},
        {"id": 2, "namn": "Kardemummabulle", "lowlarm_antal": 0},
    ]
    # FR-7: GET by id returns the object; unknown id is a JSON 404.
    r = srv.get("/api/articles/1")
    assert r.status_code == 200
    assert r.json() == {"id": 1, "namn": "Kanelbulle", "lowlarm_antal": 30}
    miss = srv.get("/api/articles/999")
    assert miss.status_code == 404
    body = miss.json()
    assert isinstance(body, dict) and "error" in body, "404 must carry a JSON error object, got {!r}".format(miss.text)


def test_duplicate_name_409_name_equivalence(srv):
    """FR-8: trim + Unicode casefold equivalence, first spelling stored; 409 creates nothing."""
    created = srv.add_article("Kanelbulle", 30)
    for dupe in (" Kanelbulle ", "KANELBULLE", "kanelbulle", "\tkanelbulle\n"):
        r = srv.post("/api/articles", json={"namn": dupe, "lowlarm_antal": 5})
        assert r.status_code == 409, "duplicate {!r} must be 409, got {}".format(dupe, r.status_code)
        assert isinstance(r.json(), dict) and "error" in r.json()
    # Unicode casefold, not ASCII lower: "GÅS" == "gas"? no — casefold of "GÅS" is "gås".
    srv.add_article("Gås", 1)
    r = srv.post("/api/articles", json={"namn": "GÅS", "lowlarm_antal": 1})
    assert r.status_code == 409, "Unicode-casefold duplicate GÅS/Gås must be 409"
    lst = srv.get("/api/articles").json()
    assert [a["namn"] for a in lst] == ["Kanelbulle", "Gås"], "409 must create nothing; first spelling stored"


def test_article_validation_400_creates_nothing(srv):
    """FR-9: bad namn or bad lowlarm_antal → 400, and nothing is created."""
    bad_bodies = [
        {"lowlarm_antal": 3},                       # namn missing
        {"namn": "", "lowlarm_antal": 3},           # namn empty
        {"namn": "   ", "lowlarm_antal": 3},         # namn whitespace-only
        {"namn": 123, "lowlarm_antal": 3},           # namn non-string
        {"namn": None, "lowlarm_antal": 3},          # namn non-string
        {"namn": "Kanelbulle"},                       # lowlarm_antal missing
        {"namn": "Kanelbulle", "lowlarm_antal": -1},  # negative
        {"namn": "Kanelbulle", "lowlarm_antal": 1.5}, # non-integer
        {"namn": "Kanelbulle", "lowlarm_antal": True},# JSON true rejected
        {"namn": "Kanelbulle", "lowlarm_antal": False},
        {"namn": "Kanelbulle", "lowlarm_antal": "5"}, # string, not JSON integer
    ]
    for body in bad_bodies:
        r = srv.post("/api/articles", json=body)
        assert r.status_code == 400, "body {!r} must be 400, got {}".format(body, r.status_code)
        assert isinstance(r.json(), dict) and "error" in r.json(), "400 body {!r}".format(r.text)
    assert srv.get("/api/articles").json() == [], "no 400 may create an article"
