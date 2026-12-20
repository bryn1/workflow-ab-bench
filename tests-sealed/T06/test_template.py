"""Weekly template PUT/GET: echo semantics, encoding, validation, atomicity.

Rows: P-7, P-8, P-9, P-10, P-11, P-12, EB-2, EB-9; FR-2, FR-8..FR-12, FR-26.
FIX-2: malformed-body legs (missing/non-list/non-dict intervall) pinned to
the closed 4xx set (NOTE-5), never a 500.
"""

from conftest import (CLOSED_4XX, ERR_BUTIK, ERR_ORDER, ERR_TID, ERR_VD, VECKODAGAR, assert_err)


def test_put_weekday_echoes_sorted_unmerged(srv):
    """P-7 / FR-8, EB-2: overlapping intervals stored as written, sorted by
    fran then till, NOT merged; response echoes veckodag + stored list."""
    sid = srv.add_store("Kolonialen")["id"]
    body = {"intervall": [{"fran": "11:30", "till": "18:00"}, {"fran": "07:00", "till": "12:00"}]}
    r = srv.put("/api/butiker/{}/oppettider/måndag".format(sid), json=body)
    assert r.status_code == 200, r.text
    assert r.json() == {"veckodag": "måndag",
                        "intervall": [{"fran": "07:00", "till": "12:00"}, {"fran": "11:30", "till": "18:00"}]}, \
        "FR-8 stored order (fran, then till), unmerged (EB-2)"


def test_weekday_path_accepts_both_encodings(srv):
    """P-8 / FR-2, FR-8: raw UTF-8 "måndag" and percent-encoded "m%C3%A5ndag"
    paths behave identically; GET reads back through either spelling."""
    sid = srv.add_store("Kolonialen")["id"]
    iv = [{"fran": "08:00", "till": "11:00"}]
    a = srv.put("/api/butiker/{}/oppettider/måndag".format(sid), json={"intervall": iv})
    assert a.status_code == 200 and a.json()["veckodag"] == "måndag", a.text
    b = srv.put("/api/butiker/{}/oppettider/m%C3%A5ndag".format(sid), json={"intervall": iv})
    assert b.status_code == 200 and b.json() == a.json(), "FR-2 percent path must behave identically"
    g1 = srv.get("/api/butiker/{}/oppettider".format(sid)).json()
    assert g1["veckodagar"][0]["intervall"] == iv, "raw path wrote the måndag row"


def test_template_read_always_seven_days(srv):
    """P-9 / FR-9: exactly 7 entries in pinned order; never-PUT weekdays [];
    stored list unmerged."""
    sid = srv.add_store("Kolonialen")["id"]
    srv.put_weekday(sid, "måndag", [{"fran": "07:00", "till": "12:00"}, {"fran": "11:30", "till": "18:00"}])
    r = srv.get("/api/butiker/{}/oppettider".format(sid))
    assert r.status_code == 200
    body = r.json()
    assert body["butik_id"] == sid
    assert [d["veckodag"] for d in body["veckodagar"]] == VECKODAGAR, "FR-9 pinned order"
    by = {d["veckodag"]: d["intervall"] for d in body["veckodagar"]}
    assert by["måndag"] == [{"fran": "07:00", "till": "12:00"}, {"fran": "11:30", "till": "18:00"}], "unmerged store (FR-9)"
    for vd in VECKODAGAR[1:]:
        assert by[vd] == [], "FR-9 never-PUT weekday reports []: " + vd
    assert_err(srv.get("/api/butiker/999/oppettider"), 404, ERR_BUTIK, "FR-9 unknown store")


def test_okänd_veckodag_400_and_order(srv):
    """P-10 / FR-10, EB-9, FR-26: "Måndag" and "Månday" → 400 byte-exact,
    nothing stored; a malformed body on a bad weekday reports the WEEKDAY error
    first (Q10 order: veckodag before times); PUT on unknown store → 404."""
    sid = srv.add_store("Kolonialen")["id"]
    for vd in ("Måndag", "Månday"):
        r = srv.put("/api/butiker/{}/oppettider/{}".format(sid, vd),
                    json={"intervall": [{"fran": "08:00", "till": "10:00"}]})
        assert_err(r, 400, ERR_VD, "FR-10 {!r}".format(vd))
    assert_err(srv.put("/api/butiker/{}/oppettider/Måndag".format(sid), json={"intervall": [{"fran": "7:00", "till": "8:00"}]}),
               400, ERR_VD, "FR-26/Q10: weekday checked before times")
    r = srv.get("/api/butiker/{}/oppettider".format(sid))
    assert all(d["intervall"] == [] for d in r.json()["veckodagar"]), "FR-10 nothing stored"
    assert_err(srv.put("/api/butiker/999/oppettider/måndag", json={"intervall": []}), 404, ERR_BUTIK, "P-10 store first")


def test_interval_shape_and_order_400_atomic(srv):
    """P-11 / FR-11: "7:00", "24:00" as fran, "12:60" → shape 400; till ≤ fran →
    order 400; each PUT atomic — previous state untouched."""
    sid = srv.add_store("Kolonialen")["id"]
    srv.put_weekday(sid, "tisdag", [{"fran": "09:00", "till": "17:00"}])
    bad_shape = [
        [{"fran": "7:00", "till": "12:00"}],
        [{"fran": "24:00", "till": "24:00"}],
        [{"fran": "09:00", "till": "12:60"}],
        [{"fran": "09:00", "till": "25:00"}],
        [{"fran": "09:00"}],
        [{"fran": "9:00", "till": "17:00"}],
        [{"fran": "09:00", "till": "17:00"}, {"fran": "7:00", "till": "8:00"}],
    ]
    for iv in bad_shape:
        r = srv.put("/api/butiker/{}/oppettider/tisdag".format(sid), json={"intervall": iv})
        assert_err(r, 400, ERR_TID, "FR-11 shape {}".format(iv))
    for iv in ([[{"fran": "17:00", "till": "09:00"}],          # till < fran (would cross midnight)
                [{"fran": "10:00", "till": "10:00"}]]):        # till == fran, not strictly greater
        r = srv.put("/api/butiker/{}/oppettider/tisdag".format(sid), json={"intervall": iv})
        assert_err(r, 400, ERR_ORDER, "FR-11 order {}".format(iv))
    by = {d["veckodag"]: d["intervall"] for d in srv.get("/api/butiker/{}/oppettider".format(sid)).json()["veckodagar"]}
    assert by["tisdag"] == [{"fran": "09:00", "till": "17:00"}], "FR-11 atomicity: failed PUTs changed nothing"
    assert all(by[vd] == [] for vd in VECKODAGAR if vd != "tisdag"), "FR-11 failed PUT touched no other day"


def test_put_empty_list_closes_weekday(srv):
    """P-12 / FR-8, Q3: PUT [] to söndag → 200 echo with empty list; GET shows []."""
    sid = srv.add_store("Kolonialen")["id"]
    r = srv.put("/api/butiker/{}/oppettider/söndag".format(sid), json={"intervall": []})
    assert r.status_code == 200 and r.json() == {"veckodag": "söndag", "intervall": []}, "FR-8 empty replace"
    by = {d["veckodag"]: d["intervall"] for d in srv.get("/api/butiker/{}/oppettider".format(sid)).json()["veckodagar"]}
    assert by["söndag"] == [], "P-12 read back []"


def test_touching_intervals_accepted_unmerged(srv):
    """P-17-setup / FR-12, EB-2: touching intervals (12:00 meets 12:00) are legal
    input, stored as written (merge happens only in /oppet and /vecka)."""
    sid = srv.add_store("Kolonialen")["id"]
    r = srv.put("/api/butiker/{}/oppettider/lördag".format(sid),
                json={"intervall": [{"fran": "09:00", "till": "12:00"}, {"fran": "12:00", "till": "17:00"}]})
    assert r.status_code == 200, "FR-12 touching intervals accepted"
    assert r.json()["intervall"] == [{"fran": "09:00", "till": "12:00"}, {"fran": "12:00", "till": "17:00"}], \
        "EB-2 stored unmerged in GET/echo"


def test_malformed_template_body_answers_pinned_400(srv):
    """FIX-2 / FR-26 category (2), NOTE-5: a PUT whose body is missing the
    "intervall" key, carries a non-list "intervall", a non-dict list item, or a
    non-object JSON body must answer 400 with a single-key {"error": …} body
    whose string is one of the pinned closed set (which member is an
    implementation choice); nothing stored. A 500/KeyError crash here would
    otherwise stay green."""
    sid = srv.add_store("Kolonialen")["id"]
    bad_bodies = (
        {"foo": 1},                                        # no "intervall" key
        {},                                                # empty object
        {"intervall": "07:00-12:00"},                      # non-list intervall
        {"intervall": 123},                                # non-list intervall (int)
        {"intervall": ["07:00"]},                          # non-dict list item
        {"intervall": [{"fran": {"v": "08:00"}, "till": "12:00"}]},  # non-string fran
        ["intervall"],                                     # non-object JSON body
    )
    for body in bad_bodies:
        r = srv.put("/api/butiker/{}/oppettider/måndag".format(sid), json=body)
        assert r.status_code == 400, \
            "FR-26(2)/FIX-2: malformed body {!r} → expected 400, got {} {!r}".format(body, r.status_code, r.text[:200])
        assert r.headers["Content-Type"].startswith("application/json"), \
            "FR-2: malformed-body error must be JSON, got {!r}".format(r.headers.get("Content-Type"))
        err = r.json()
        assert set(err.keys()) == {"error"}, "FR-2 single-key error body for {!r}: {!r}".format(body, err)
        assert err["error"] in CLOSED_4XX, \
            "NOTE-5 closed set: {!r} error {!r} is not a pinned string".format(body, err["error"])
    by = {d["veckodag"]: d["intervall"] for d in srv.get("/api/butiker/{}/oppettider".format(sid)).json()["veckodagar"]}
    assert all(by[vd] == [] for vd in VECKODAGAR), "FR-11 atomicity: malformed PUTs stored nothing"
