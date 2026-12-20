"""T07 P-legs: pupils — creation, listing, name validation, uniqueness, cascade delete.

Cites: FR-4, FR-5, FR-6, FR-7, FR-8, FR-26, EB-8, Q7.
"""

from conftest import assert_json_ct, json_of, mean_str


def test_p01_factory_empty(srv):
    """FR-5, FR-11, FR-25, FR-3: fresh DB → [] lists, {"ranking": []}, JSON content type."""
    for path in ("/api/elev", "/api/amne"):
        r = srv.get(path)
        assert r.status_code == 200, "{} got {}".format(path, r.status_code)
        assert_json_ct(r)
        assert json_of(r) == [], "{} must be [] factory-empty, got {!r}".format(path, r.content)
    r = srv.get("/api/ranking")
    assert r.status_code == 200
    assert_json_ct(r)
    assert json_of(r) == {"ranking": []}, "ranking must be empty factory-empty: {!r}".format(r.content)


def test_p02_pupil_create_and_list(srv):
    """FR-4, FR-5: 201 {"id","name"} with ids 1,2,3,... in creation order; GET asc id order."""
    for i, name in enumerate(["Alice", "Bo", "Stina"], 1):
        r = srv.post("/api/elev", json={"name": name})
        assert r.status_code == 201, "POST {} got {}".format(name, r.status_code)
        assert_json_ct(r)
        body = json_of(r)
        assert set(body) == {"id", "name"}, "FR-4 create body keys must be id,name: {!r}".format(body)
        assert body["id"] == i and body["name"] == name, "FR-4/5: got {!r}".format(body)
    listing = json_of(srv.get("/api/elev"))
    assert listing == [{"id": 1, "name": "Alice"}, {"id": 2, "name": "Bo"}, {"id": 3, "name": "Stina"}], \
        "FR-5: GET /api/elev must list all pupils ascending by id, got {!r}".format(listing)


def test_p03_pupil_name_400s(srv):
    """FR-7 + FR-26: missing/empty/whitespace/non-string name → 400 {"error": "Ogiltig indata"}, nothing created."""
    for body in ({}, {"name": ""}, {"name": "   "},
                 {"name": 5}, {"name": 1.5}, {"name": True}, {"name": None}, {"name": ["Alice"]}):
        r = srv.post("/api/elev", json=body)
        assert r.status_code == 400, "FR-7: body {!r} must be 400, got {}".format(body, r.status_code)
        assert json_of(r) == {"error": "Ogiltig indata"}, "FR-26 400 body for {!r}: {!r}".format(body, r.content)
    assert json_of(srv.get("/api/elev")) == [], "FR-7: nothing may be created by the 400 legs"


def test_p04_pupil_duplicate_rule(srv):
    """FR-6 + EB-8: trimmed, case-insensitive duplicate → 409; stored name keeps the first spelling."""
    srv.add_pupil("Bo")
    for dup in (" bo ", "BO", "Bo", "bO"):
        r = srv.post("/api/elev", json={"name": dup})
        assert r.status_code == 409, "FR-6: duplicate {!r} must be 409, got {}".format(dup, r.status_code)
        assert json_of(r) == {"error": "Finns redan"}, "FR-26 409 body: {!r}".format(r.content)
    listing = json_of(srv.get("/api/elev"))
    assert listing == [{"id": 1, "name": "Bo"}], \
        "FR-6/EB-8: only the first spelling, byte-exact, may exist: {!r}".format(listing)


def test_p05_pupil_cascade_delete(srv):
    """FR-8, Q7: DELETE pupil 204 removes the pupil and all its grade rows everywhere; unknown id 404; the name may come back as a brand-new record."""
    srv.run_seed_sequence()
    srv.run_worked_sequence()
    alice_snitt_before = srv.get("/api/elev/1/snitt").content

    r = srv.delete("/api/elev/2")  # Bo: rows 4,5,6
    assert r.status_code == 204, "FR-8: DELETE existing pupil must be 204, got {}".format(r.status_code)
    assert r.content == b"", "FR-3: successful DELETE must have no body"

    ids = [e["id"] for e in json_of(srv.get("/api/elev"))]
    assert ids == [1, 3, 4, 5], "FR-8: deleted pupil must vanish from GET /api/elev: {!r}".format(ids)
    assert srv.get("/api/elev/2/snitt").status_code == 404, "FR-8: snitt of deleted pupil must 404"
    assert srv.get("/api/elev/2/betyg").status_code == 404, "FR-8: betyg of deleted pupil must 404"
    assert json_of(srv.get("/api/elev/1/snitt")).get("mean") is not None  # control: Alice survives
    assert srv.get("/api/elev/1/snitt").content == alice_snitt_before, "Q7: other pupils untouched"
    ranking = json_of(srv.get("/api/ranking"))["ranking"]
    assert all(e["elev_id"] != 2 for e in ranking), "FR-8: deleted pupil must vanish from ranking"

    r = srv.delete("/api/elev/2")
    assert r.status_code == 404, "FR-8: DELETE unknown id must be 404, got {}".format(r.status_code)
    assert json_of(r) == {"error": "Hittades inte"}

    new = srv.add_pupil("Bo")  # Q7: name free again after delete → brand-new record
    assert new["id"] not in ids, "Q7: recreation must not collide with existing ids: {!r}".format(new)
    snitt = json_of(srv.get("/api/elev/{}/snitt".format(new["id"])))
    assert mean_str(snitt) is None and snitt["total_hp"] == 0 and snitt["passed_count"] == 0 \
        and snitt["all_passed"] is False, "Q7: recreated pupil starts zero-graded: {!r}".format(snitt)
