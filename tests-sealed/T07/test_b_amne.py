"""T07 P-legs: subjects — creation, hp bounds, validation, uniqueness, cascade delete.

Cites: FR-9, FR-10, FR-11, FR-12, FR-26, EB-7.
"""

from conftest import assert_json_ct, json_of, mean_str


def test_p06_subject_create_and_hp_bounds(srv):
    """FR-9, FR-11: 201 {"id","name","hp"}, ids 1,2,... asc; hp bounds 1 and 6 are accepted."""
    for i, (name, hp) in enumerate([("Matte", 1), ("Musik", 6)], 1):
        r = srv.post("/api/amne", json={"name": name, "hp": hp})
        assert r.status_code == 201, "POST {} hp={} got {}".format(name, hp, r.status_code)
        assert_json_ct(r)
        body = json_of(r)
        assert set(body) == {"id", "name", "hp"}, "FR-9 create body keys: {!r}".format(body)
        assert body["id"] == i and body["name"] == name and body["hp"] == hp, "FR-9: got {!r}".format(body)
    assert json_of(srv.get("/api/amne")) == [
        {"id": 1, "name": "Matte", "hp": 1},
        {"id": 2, "name": "Musik", "hp": 6},
    ], "FR-11: GET /api/amne asc id order"


def test_p07_subject_400s(srv):
    """FR-10 + EB-7: hp as "3", 2.5, 0, 7, true, missing and bad names → each 400, GET /api/amne unchanged."""
    for hp in ("3", "två", 2.5, 0, 7, -1, True, 100):
        r = srv.post("/api/amne", json={"name": "X", "hp": hp})
        assert r.status_code == 400, "FR-10: hp {!r} must be 400, got {}".format(hp, r.status_code)
        assert json_of(r) == {"error": "Ogiltig indata"}, "FR-26: {!r}".format(r.content)
    for body in ({"name": "X"}, {}, {"name": ""}, {"name": "  "}, {"name": 5}, {"name": True}):
        r = srv.post("/api/amne", json=body)
        assert r.status_code == 400, "FR-10: body {!r} must be 400, got {}".format(body, r.status_code)
        assert json_of(r) == {"error": "Ogiltig indata"}
    assert json_of(srv.get("/api/amne")) == [], "FR-10/EB-7: GET /api/amne unchanged by every 400"


def test_p08_subject_duplicate_409(srv):
    """FR-10 (FR-6 rule): duplicate subject name (trimmed, case-insensitive) → 409, nothing created, first record untouched."""
    srv.add_subject("Matte", 3)
    for dup in (" matte ", "MATTE", "Matte"):
        r = srv.post("/api/amne", json={"name": dup, "hp": 4})
        assert r.status_code == 409, "FR-10: duplicate {!r} must be 409, got {}".format(dup, r.status_code)
        assert json_of(r) == {"error": "Finns redan"}
    assert json_of(srv.get("/api/amne")) == [{"id": 1, "name": "Matte", "hp": 3}], \
        "FR-10: 409 creates nothing and must not mutate the stored row"


def test_p09_subject_delete_cascade(srv):
    """FR-12: DELETE subject 204 destroys its grade rows; snitt recomputes immediately; unknown id 404 removes nothing."""
    srv.run_seed_sequence()
    srv.run_worked_sequence()
    bo_snitt_before = srv.get("/api/elev/2/snitt").content  # Bo untouched by this delete

    r = srv.delete("/api/amne/8")  # Idrott (hp 6) — David's F row 13
    assert r.status_code == 204, "FR-12: DELETE existing subject must be 204, got {}".format(r.status_code)
    assert r.content == b"", "FR-3: successful DELETE has no body"

    assert [e["name"] for e in json_of(srv.get("/api/amne"))] == \
        ["Matte", "Svenska", "Historie", "Biologi", "Musik", "Bild", "Slöjd"], "FR-12: subject gone from list"
    david_betyg = json_of(srv.get("/api/elev/4/betyg"))
    assert all(e["amne_id"] != 8 for e in david_betyg["entries"]), \
        "FR-12: grade rows referencing the subject must be destroyed: {!r}".format(david_betyg)
    # David after losing the Idrott F row: N=26 stays, T=16-6=10 → 26/10 = 2.60 exactly
    david = json_of(srv.get("/api/elev/4/snitt"))
    assert mean_str(david) == "2.60" and david["total_hp"] == 10, \
        "FR-12: snitt must recompute immediately, got {!r}".format(david)
    assert srv.get("/api/elev/2/snitt").content == bo_snitt_before, "FR-12: unaffected pupil byte-identical"

    r = srv.delete("/api/amne/99")
    assert r.status_code == 404, "FR-12: DELETE unknown subject must be 404, got {}".format(r.status_code)
    assert json_of(r) == {"error": "Hittades inte"}
    assert len(json_of(srv.get("/api/amne"))) == 7, "FR-12: unknown-id DELETE removes nothing"
