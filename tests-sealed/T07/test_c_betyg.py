"""T07 P-legs: grade rows — POST/PUT/DELETE /api/betyg, validation order, uniqueness.

Cites: FR-13..FR-19, FR-27, EB-5, EB-7, EB-9, Q1, Q2, Q4, Q6.
"""

from conftest import assert_json_ct, json_of, mean_str

ROW_KEYS = {"id", "elev_id", "amne_id", "amne_name", "hp", "grade", "points", "passed"}


def test_p10_betyg_row_shape(srv, seeded):
    """FR-13, FR-14: created row is exactly {"id","elev_id","amne_id","amne_name","hp","grade","points","passed"} with pinned points and passed=points≥12."""
    r = srv.post("/api/betyg", json={"elev_id": 1, "amne_id": 1, "grade": "A"})
    assert r.status_code == 201, "FR-14: valid POST must be 201, got {}".format(r.status_code)
    assert_json_ct(r)
    row = json_of(r)
    assert set(row) == ROW_KEYS, "FR-14 row shape keys: {!r}".format(row)
    assert row["id"] == 1 and row["elev_id"] == 1 and row["amne_id"] == 1, "FR-14 ids: {!r}".format(row)
    assert row["amne_name"] == "Matte" and row["hp"] == 3, "FR-14: amne_name/hp copied from subject: {!r}".format(row)
    assert row["grade"] == "A" and row["points"] == 20.0 and row["passed"] is True, \
        "FR-13/14: A must be 20.0 godkänd: {!r}".format(row)

    r = srv.post("/api/betyg", json={"elev_id": 2, "amne_id": 3, "grade": "F"})
    row = json_of(r)
    assert row["id"] == 2, "FR-14: rows numbered in creation order: {!r}".format(row)
    assert row["points"] == 0.0 and row["passed"] is False, "FR-13/14: F must be 0.0 underkänd: {!r}".format(row)


def test_p11_godkand_boundary(srv, seeded):
    """FR-22 + Q6: the godkänd cut is inclusive at 12.0 — E (exactly 12.0) is godkänd, only F is not."""
    e_row = json_of(srv.post("/api/betyg", json={"elev_id": 5, "amne_id": 1, "grade": "E"}))
    assert e_row["points"] == 12.0 and e_row["passed"] is True, \
        "Q6: E sits exactly on the cut and is godkänd: {!r}".format(e_row)
    snitt = json_of(srv.get("/api/elev/5/snitt"))
    assert snitt["passed_count"] == 1 and snitt["all_passed"] is True, \
        "FR-22: one godkänd row → all_passed true: {!r}".format(snitt)

    f_row = json_of(srv.post("/api/betyg", json={"elev_id": 5, "amne_id": 2, "grade": "F"}))
    assert f_row["points"] == 0.0 and f_row["passed"] is False, "Q6: F is underkänd: {!r}".format(f_row)
    snitt = json_of(srv.get("/api/elev/5/snitt"))
    assert snitt["passed_count"] == 1 and snitt["all_passed"] is False, \
        "FR-22: one underkänd row kills all_passed but not passed_count: {!r}".format(snitt)


def test_p12_betyg_shape_400s(srv, seeded):
    """FR-15 + EB-7: every malformed body → 400 {"error": "Ogiltig indata"} and the views stay unchanged."""
    before = srv.get("/api/elev/1/betyg").content
    for body in (
        {"elev_id": 1, "amne_id": 1, "grade": "a"},   # lowercase
        {"elev_id": 1, "amne_id": 1, "grade": "G"},   # outside A–F
        {"elev_id": 1, "amne_id": 1, "grade": ""},    # empty
        {"elev_id": 1, "amne_id": 1, "grade": "AB"},  # multi-character
        {"elev_id": 1, "amne_id": 1, "grade": 5},     # non-string
        {"elev_id": 1, "amne_id": 1, "grade": True},  # boolean
        {"elev_id": 1, "amne_id": 1},                 # missing grade
        {"elev_id": 0, "amne_id": 1, "grade": "A"},   # id ≤ 0
        {"elev_id": -2, "amne_id": 1, "grade": "A"},
        {"elev_id": "1", "amne_id": 1, "grade": "A"},  # id as string
        {"elev_id": True, "amne_id": 1, "grade": "A"},  # id as boolean
        {"elev_id": 1.5, "amne_id": 1, "grade": "A"},   # non-integer id
        {"amne_id": 1, "grade": "A"},                    # missing elev_id
        {"elev_id": 1, "amne_id": 0, "grade": "A"},
        {"elev_id": 1, "amne_id": "1", "grade": "A"},
        {"elev_id": 1, "amne_id": True, "grade": "A"},
        {"elev_id": 1, "grade": "A"},                    # missing amne_id
    ):
        r = srv.post("/api/betyg", json=body)
        assert r.status_code == 400, "FR-15: body {!r} must be 400, got {}".format(body, r.status_code)
        assert json_of(r) == {"error": "Ogiltig indata"}, "FR-26: {!r}".format(r.content)
    r = srv.session.post(srv.base + "/api/betyg", data="{not json", timeout=10)
    assert r.status_code == 400, "FR-15: unparseable JSON must be 400, got {}".format(r.status_code)
    assert srv.get("/api/elev/1/betyg").content == before, "EB-7: views unchanged by every 400"


def test_p13_betyg_validation_order(srv, worked):
    """FR-15: order is shape → existence → duplicate. Well-formed unknown ids 404; malformed 400 even when a duplicate pair exists."""
    alice_before = srv.get("/api/elev/1/betyg").content
    for body, code in (
        ({"elev_id": 999, "amne_id": 1, "grade": "A"}, 404),   # unknown pupil (EB-7)
        ({"elev_id": 1, "amne_id": 999, "grade": "A"}, 404),   # unknown subject
        ({"elev_id": 999, "amne_id": 1, "grade": "a"}, 400),   # shape beats existence
        ({"elev_id": 0, "amne_id": 1, "grade": "A"}, 400),     # malformed id, not 404 (EB-7)
        ({"elev_id": "1", "amne_id": 1, "grade": "A"}, 400),
        ({"elev_id": 1, "amne_id": 1, "grade": "B"}, 409),     # valid shape, both exist → duplicate (FR-16)
        ({"elev_id": 1, "amne_id": 1, "grade": "a"}, 400),     # shape even for an existing pair
    ):
        r = srv.post("/api/betyg", json=body)
        assert r.status_code == code, "FR-15: {!r} must be {}, got {} ({!r})".format(body, code, r.status_code, r.content)
    assert srv.get("/api/elev/1/betyg").content == alice_before, "FR-15: 400/404/409 legs create nothing"
    r = srv.post("/api/betyg", json={"elev_id": 999, "amne_id": 999, "grade": "A"})
    assert json_of(r) == {"error": "Hittades inte"}, "FR-26 404 body: {!r}".format(r.content)


def test_p14_duplicate_pair_keeps_first_write(srv, worked):
    """FR-16 + EB-5: second POST for an existing pair → 409; the first row keeps id/grade/points and snitt stays byte-identical."""
    snitt_before = srv.get("/api/elev/1/snitt").content
    rows_before = srv.get("/api/elev/1/betyg").content

    r = srv.post("/api/betyg", json={"elev_id": 1, "amne_id": 1, "grade": "F"})
    assert r.status_code == 409, "FR-16: duplicate pair must be 409, got {}".format(r.status_code)
    assert json_of(r) == {"error": "Finns redan"}

    assert srv.get("/api/elev/1/betyg").content == rows_before, \
        "FR-16: existing row keeps its grade/id byte-identically"
    assert srv.get("/api/elev/1/snitt").content == snitt_before, \
        "EB-5: snitt views keep the old numbers byte-identically after the 409"


def test_p15_put_unknown_id_404(srv, seeded):
    """FR-17 + EB-9: PUT checks existence before shape — unknown/zero/negative/non-numeric ids 404 even with a valid or invalid grade."""
    for path in ("/api/betyg/999", "/api/betyg/0", "/api/betyg/-3", "/api/betyg/abc", "/api/betyg/1.5"):
        for grade_body in ({"grade": "A"}, {"grade": "z"}, {}):
            r = srv.put(path, json=grade_body)
            assert r.status_code == 404, \
                "FR-17/EB-9: PUT {} {!r} must be 404, got {}".format(path, grade_body, r.status_code)
            assert json_of(r) == {"error": "Hittades inte"}
        r = srv.delete(path)
        assert r.status_code == 404, "EB-9: DELETE {} must be 404, got {}".format(path, r.status_code)
    assert json_of(srv.get("/api/elev/1/betyg"))["entries"] == [], "EB-9: nothing was created by the 404 legs"


def test_p16_put_invalid_grade_leaves_row(srv, worked):
    """FR-17: existing row + invalid grade → 400 and the row is byte-unchanged."""
    bo_before = srv.get("/api/elev/2/betyg").content
    snitt_before = srv.get("/api/elev/2/snitt").content
    for body in ({"grade": "f"}, {"grade": "G"}, {"grade": ""}, {"grade": "AA"}, {"grade": 5}, {"grade": True}, {}):
        r = srv.put("/api/betyg/4", json=body)  # Bo's Matte row (id 4)
        assert r.status_code == 400, "FR-17: PUT row 4 {!r} must be 400, got {}".format(body, r.status_code)
        assert json_of(r) == {"error": "Ogiltig indata"}
    assert srv.get("/api/elev/2/betyg").content == bo_before, "FR-17: row byte-unchanged after every 400"
    assert srv.get("/api/elev/2/snitt").content == snitt_before


def test_p17_put_last_write_wins(srv, worked):
    """FR-17 + Q4: PUT updates the addressed row in place — same id/pupil/subject, new grade/points/passed; snitt recomputes."""
    r = srv.put("/api/betyg/4", json={"grade": "A"})  # Bo's Matte F → A
    assert r.status_code == 200, "FR-17: valid PUT must be 200, got {}".format(r.status_code)
    assert_json_ct(r)
    row = json_of(r)
    assert row["id"] == 4 and row["elev_id"] == 2 and row["amne_id"] == 1, "FR-17: row keeps id/pupil/subject: {!r}".format(row)
    assert row["grade"] == "A" and row["amne_name"] == "Matte" and row["hp"] == 3, "FR-17: {!r}".format(row)
    assert row["points"] == 20.0 and row["passed"] is True, "FR-17: re-derived per FR-14: {!r}".format(row)

    snitt = json_of(srv.get("/api/elev/2/snitt"))
    assert mean_str(snitt) == "18.22", "FR-20: N=164 T=9 → 18.222… → \"18.22\": {!r}".format(snitt)
    assert snitt["total_hp"] == 9 and snitt["passed_count"] == 3 and snitt["all_passed"] is True

    r2 = srv.put("/api/betyg/4", json={"grade": "F"})  # last write wins, row id stays
    assert r2.status_code == 200 and json_of(r2)["id"] == 4
    assert mean_str(json_of(srv.get("/api/elev/2/snitt"))) == "11.56", "Q4: reverting must restore the old mean"


def test_p18_delete_betyg_counts_missing_then_fresh_id(srv, worked):
    """FR-18 + Q2 + Q4: DELETE 204; the row counts as missing (excluded from BOTH sums, never zero-padded); re-DELETE 404; a fresh POST for the pair gets a brand-new id."""
    r = srv.delete("/api/betyg/1")  # Alice's Matte A (hp 3, 60.0 product)
    assert r.status_code == 204, "FR-18: DELETE existing row must be 204, got {}".format(r.status_code)
    assert r.content == b"", "FR-3: successful DELETE has no body"

    snitt = json_of(srv.get("/api/elev/1/snitt"))
    assert mean_str(snitt) == "18.40", "Q2: missing excludes hp 3: N=92 T=5 → \"18.40\": {!r}".format(snitt)
    assert snitt["total_hp"] == 5 and snitt["passed_count"] == 2 and snitt["all_passed"] is True

    r = srv.delete("/api/betyg/1")
    assert r.status_code == 404, "EB-9: DELETE of an already-deleted row must be 404"
    assert json_of(r) == {"error": "Hittades inte"}

    row = srv.add_grade(1, 1, "C")  # Q4: the deleted pair may take a brand-new row
    assert row["id"] != 1, "Q4: a deleted row must not come back with its old id: {!r}".format(row)
    assert row["grade"] == "C" and row["points"] == 16.0 and row["passed"] is True
    entries = json_of(srv.get("/api/elev/1/betyg"))["entries"]
    assert {e["amne_id"] for e in entries} == {1, 2, 3}, "FR-19/18: fresh pair row is listed: {!r}".format(entries)
    # Alice now: Matte C 16×3=48 + Svenska A 80 + Historie E 12 → N=140, T=8 → 17.50 exactly
    snitt = json_of(srv.get("/api/elev/1/snitt"))
    assert mean_str(snitt) == "17.50" and snitt["total_hp"] == 8 \
        and snitt["passed_count"] == 3 and snitt["all_passed"] is True, "{!r}".format(snitt)


def test_p19_betyg_view(srv, worked):
    """FR-19: GET /api/elev/<id>/betyg → {"elev_id","name","entries"} sorted by ascending amne_id; [] with no rows; unknown id 404."""
    body = json_of(srv.get("/api/elev/4/betyg"))
    assert set(body) == {"elev_id", "name", "entries"}, "FR-19 view keys: {!r}".format(list(body))
    assert body["elev_id"] == 4 and body["name"] == "David"
    amne_ids = [e["amne_id"] for e in body["entries"]]
    assert amne_ids == [3, 5, 6, 7, 8], "FR-19: entries sorted by ascending amne_id: {!r}".format(amne_ids)
    assert all(set(e) == ROW_KEYS for e in body["entries"]), "FR-19: entries carry the FR-14 row shape"

    elin = json_of(srv.get("/api/elev/5/betyg"))
    assert elin["entries"] == [], "FR-19/EB-1: a pupil with no rows has [] entries: {!r}".format(elin)

    r = srv.get("/api/elev/99/betyg")
    assert r.status_code == 404, "FR-19: unknown pupil must 404, got {}".format(r.status_code)
    assert json_of(r) == {"error": "Hittades inte"}


def test_p20_unknown_fields_ignored(srv):
    """FR-27: unknown request fields are accepted and ignored; the stored rows match the known-field contract."""
    pupil = json_of(srv.post("/api/elev", json={"name": "Zoe", "ovantat": 1}))
    assert pupil == {"id": 1, "name": "Zoe"}, "FR-27: {!r}".format(pupil)
    amne = json_of(srv.post("/api/amne", json={"name": "Musik", "hp": 6, "x": True}))
    assert amne == {"id": 1, "name": "Musik", "hp": 6}
    row = json_of(srv.post("/api/betyg", json={"elev_id": 1, "amne_id": 1, "grade": "A", "skrap": "yr"}))
    assert row["grade"] == "A" and row["points"] == 20.0 and row["hp"] == 6
    upd = json_of(srv.put("/api/betyg/{}".format(row["id"]), json={"grade": "B", "ovantat": None}))
    assert upd["grade"] == "B" and upd["points"] == 18.0, "FR-27: PUT ignores unknown fields: {!r}".format(upd)

