"""Exception calendar: create, normalize, validate, conflict, list, delete.

Rows: P-13, P-14, P-15, EB-5; FR-13..FR-17, FR-26; Q5, Q10 field order.
FIX-1: FR-26/Q10 body-format-400-before-conflict-409 leg; FIX-2: missing
datum/typ key legs (FR-15 reading, NOTE-7).
"""

from conftest import (ERR_BUTIK, ERR_DATUM, ERR_DUPT, ERR_HALVA, ERR_ORDER,
                      ERR_STANGD_TIDER, ERR_TID, ERR_TYP, ERR_UID, assert_err)


def test_stängd_exception_lifecycle(srv):
    """P-13 / FR-13, FR-14, FR-16: stängd stores null times; any fran/till
    presence (even null) → 400; duplicate datum same store → 409 nothing created;
    same datum on a different store succeeds independently (EB-5, Q5)."""
    sid = srv.add_store("Kolonialen")["id"]
    r = srv.post("/api/butiker/{}/undantag".format(sid), json={"datum": "2026-01-06", "typ": "stängd"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["id"] == 1 and body["datum"] == "2026-01-06" and body["typ"] == "stängd", "FR-13 201 shape"
    assert body["fran"] is None and body["till"] is None, "FR-13 stängd stores null times"
    assert set(body.keys()) == {"id", "datum", "typ", "fran", "till"}, "FR-13 exact keys"
    for extra in ({"fran": "10:00", "till": "12:00"}, {"fran": None}):
        r = srv.post("/api/butiker/{}/undantag".format(sid),
                     dict({"datum": "2026-02-10", "typ": "stängd"}, **extra))
        assert_err(r, 400, ERR_STANGD_TIDER, "FR-14 stängd with {} present".format(extra))
    r = srv.post("/api/butiker/{}/undantag".format(sid), json={"datum": "2026-01-06", "typ": "öppen"})
    assert_err(r, 409, ERR_DUPT, "FR-16 duplicate datum")
    assert len(srv.get("/api/butiker/{}/undantag".format(sid)).json()) == 1, "FR-16 nothing created"
    other = srv.add_store("Vaken Kiosk")["id"]
    r = srv.post("/api/butiker/{}/undantag".format(other), json={"datum": "2026-01-06", "typ": "stängd"})
    assert r.status_code == 201, "FR-16/EB-5 same date on a different store succeeds"
    assert r.json()["id"] == 1, "FR-13 exception ids ascend from 1 PER STORE"


def test_öppen_exception_normalization_and_validation(srv):
    """P-14 / FR-13, FR-14, FR-15: no times → normalized 00:00–24:00; exactly
    one of fran/till → 400 halves string; bad typ → typ string; impossible
    calendar date → datum string; times validated FR-11-style."""
    sid = srv.add_store("Kolonialen")["id"]
    r = srv.post("/api/butiker/{}/undantag".format(sid), json={"datum": "2026-01-11", "typ": "öppen"})
    assert r.status_code == 201 and r.json() == {"id": 1, "datum": "2026-01-11", "typ": "öppen",
                                                 "fran": "00:00", "till": "24:00"}, "FR-13 full-day normalization"
    r = srv.post("/api/butiker/{}/undantag".format(sid), json={"datum": "2026-01-12", "typ": "öppen", "fran": "10:00"})
    assert_err(r, 400, ERR_HALVA, "FR-14 half pair")
    r = srv.post("/api/butiker/{}/undantag".format(sid), json={"datum": "2026-01-12", "typ": "oppet"})
    assert_err(r, 400, ERR_TYP, "FR-15 typ not stängd/öppen")
    for datum in ("2026-02-30", "2026-13-01", "2026-1-01", "20260101", "2026-01-01T00:00"):
        r = srv.post("/api/butiker/{}/undantag".format(sid), json={"datum": datum, "typ": "öppen"})
        assert_err(r, 400, ERR_DATUM, "FR-15 datum {!r}".format(datum))
    r = srv.post("/api/butiker/{}/undantag".format(sid),
                 json={"datum": "2026-01-12", "typ": "öppen", "fran": "24:00", "till": "24:00"})
    assert_err(r, 400, ERR_TID, "FR-11 shape applies to exception times too")
    r = srv.post("/api/butiker/{}/undantag".format(sid),
                 json={"datum": "2026-01-12", "typ": "öppen", "fran": "17:00", "till": "09:00"})
    assert_err(r, 400, "från måste ligga före till; intervallet får inte korsa midnatt", "FR-11 order for exceptions")
    assert [e["datum"] for e in srv.get("/api/butiker/{}/undantag".format(sid)).json()] == ["2026-01-11"], \
        "FR-14/FR-15 rejects created nothing"
    # past dates are as valid as future ones (FR-15, Q7): service has no clock
    r = srv.post("/api/butiker/{}/undantag".format(sid), json={"datum": "2019-06-05", "typ": "stängd"})
    assert r.status_code == 201, "FR-15 past dates accepted"


def test_undantag_field_order_datum_then_typ(srv):
    """Q10/FR-26 pinned order (veckodag, datum, typ, times): with both datum and
    typ invalid, the DATUM error is reported; bad typ on a real date reports typ."""
    sid = srv.add_store("Kolonialen")["id"]
    r = srv.post("/api/butiker/{}/undantag".format(sid), json={"datum": "2026-02-30", "typ": "bad"})
    assert_err(r, 400, ERR_DATUM, "Q10 datum before typ")
    r = srv.post("/api/butiker/{}/undantag".format(sid), json={"datum": "2026-01-15", "typ": "bad"})
    assert_err(r, 400, ERR_TYP, "Q10 typ error when datum ok")


def test_body_format_400_precedes_conflict_409(srv):
    """FIX-1 / FR-26, Q10: precedence is (1) store 404, (2) body shape/format
    400, (3) uniqueness 409 LAST — the response carries the FIRST failing
    check. A duplicate `datum` COMBINED with a format error must answer the
    400 error string, never 409: shape violation, order violation and invalid
    typ each on an already-taken datum. A uniqueness-before-times
    implementation would answer 409 here and stay green otherwise."""
    sid = srv.add_store("Kolonialen")["id"]
    srv.add_undantag(sid, {"datum": "2026-01-06", "typ": "stängd"})   # occupies 2026-01-06
    # dup datum + malformed times (fran "24:00" is not a legal fran, FR-11 shape)
    r = srv.post("/api/butiker/{}/undantag".format(sid),
                 json={"datum": "2026-01-06", "typ": "öppen", "fran": "24:00", "till": "24:00"})
    assert_err(r, 400, ERR_TID, "FR-26/Q10: times-shape 400 must precede dup 409")
    # dup datum + order violation (shapes legal, till < fran)
    r = srv.post("/api/butiker/{}/undantag".format(sid),
                 json={"datum": "2026-01-06", "typ": "öppen", "fran": "17:00", "till": "09:00"})
    assert_err(r, 400, ERR_ORDER, "FR-26/Q10: times-order 400 must precede dup 409")
    # dup datum + invalid typ
    r = srv.post("/api/butiker/{}/undantag".format(sid),
                 json={"datum": "2026-01-06", "typ": "oppet"})
    assert_err(r, 400, ERR_TYP, "FR-26/Q10: typ 400 must precede dup 409")
    assert [e["datum"] for e in srv.get("/api/butiker/{}/undantag".format(sid)).json()] == ["2026-01-06"], \
        "FR-26 rejects created nothing"
    # control: the same datum with a fully valid body IS the 409
    assert_err(srv.post("/api/butiker/{}/undantag".format(sid), json={"datum": "2026-01-06", "typ": "öppen"}),
               409, ERR_DUPT, "FR-16 control: valid dup body still 409")


def test_missing_datum_or_typ_answers_pinned_400(srv):
    """FIX-2 / FR-15 (NOTE-7 reading): a missing `datum` does not match the
    pinned regex → 400 datum string; a missing `typ` → 400 typ string; both
    missing → datum (field order, FR-26); non-string datum → datum string.
    Nothing created."""
    sid = srv.add_store("Kolonialen")["id"]
    cases = (
        ({}, ERR_DATUM, "both keys missing → datum first (FR-26 field order)"),
        ({"typ": "öppen"}, ERR_DATUM, "missing datum"),
        ({"typ": "stängd"}, ERR_DATUM, "missing datum (stängd)"),
        ({"datum": None, "typ": "öppen"}, ERR_DATUM, "null datum"),
        ({"datum": 20260105, "typ": "öppen"}, ERR_DATUM, "non-string datum"),
        ({"datum": "2026-01-05"}, ERR_TYP, "missing typ"),
        ({"datum": "2026-01-05", "fran": "10:00", "till": "12:00"}, ERR_TYP, "missing typ with times"),
    )
    for body, msg, why in cases:
        assert_err(srv.post("/api/butiker/{}/undantag".format(sid), json=body), 400, msg, "FR-15/FIX-2 " + why)
    assert srv.get("/api/butiker/{}/undantag".format(sid)).json() == [], "FR-15 key-missing rejects created nothing"


def test_undantag_list_sorted_by_datum_and_delete(seeded):
    """P-15 / FR-17: seeded GET lists sorted by datum ascending → id order
    [4,5,1,2,3]; DELETE own → 204 then gone; second DELETE → 404; another
    store's uid → 404 "undantag finns inte" and removes nothing."""
    srv, sid, ids = seeded
    lst = srv.get("/api/butiker/{}/undantag".format(sid))
    assert lst.status_code == 200
    got = lst.json()
    assert [e["id"] for e in got] == [4, 5, 1, 2, 3], "P-15 datum-ascending ids"
    assert [e["datum"] for e in got] == ["2025-12-31", "2026-01-03", "2026-01-06", "2026-01-09", "2026-01-11"]
    assert all(set(e.keys()) == {"id", "datum", "typ", "fran", "till"} for e in got), "FR-17 exact keys"
    d = srv.delete("/api/butiker/{}/undantag/1".format(sid))
    assert d.status_code == 204 and d.content == b"", "FR-17 204 no body"
    assert [e["id"] for e in srv.get("/api/butiker/{}/undantag".format(sid)).json()] == [4, 5, 2, 3]
    # uid 1 now exists ONLY on another store — deleting it through store 1 must 404 (FR-17 scoping)
    other = srv.add_store("Vaken Kiosk")["id"]
    foreign = srv.add_undantag(other, {"datum": "2026-03-03", "typ": "stängd"})
    assert foreign["id"] == 1, "FR-13 ids ascend from 1 per store"
    r = srv.delete("/api/butiker/{}/undantag/1".format(sid))
    assert_err(r, 404, ERR_UID, "FR-17 uid belonging to another store")
    assert len(srv.get("/api/butiker/{}/undantag".format(sid)).json()) == 4, "FR-17 removed nothing"
    assert len(srv.get("/api/butiker/{}/undantag".format(other)).json()) == 1, "FR-17 foreign row intact"
    d = srv.delete("/api/butiker/{}/undantag/3".format(sid))
    assert d.status_code == 204, "FR-17 delete own exception"
    assert [e["id"] for e in srv.get("/api/butiker/{}/undantag".format(sid)).json()] == [4, 5, 2]
    assert_err(srv.delete("/api/butiker/{}/undantag/3".format(sid)), 404, ERR_UID, "FR-17/Q9 second delete 404")
    assert_err(srv.delete("/api/butiker/{}/undantag/999".format(sid)), 404, ERR_UID, "FR-17 unknown uid")
    assert_err(srv.get("/api/butiker/999/undantag"), 404, ERR_BUTIK, "FR-17 unknown store")
