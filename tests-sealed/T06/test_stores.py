"""Store CRUD, ids, cascade, unknown routes, content types.

Rows: P-1, P-2, P-3, P-4, P-5, P-6, P-26, EB-10; FR-1..FR-7, FR-25, FR-26, FR-28.
"""

from conftest import (ERR_BUTIK, ERR_DUP, ERR_HITTAS, ERR_NAMN, assert_err)


def test_boot_answers_empty_on_pinned_env_form(srv):
    """P-1 / FR-1, FR-2, FR-4, EB-10: booted via env dict {"PORT", "ÖPPETRIDR_DB"}
    on a fresh DB file; GET /api/butiker answers 200 [] with JSON content type;
    every /api/butiker/<id>/ route 404s on the factory-empty service."""
    r = srv.get("/api/butiker")
    assert r.status_code == 200
    assert r.headers["Content-Type"].startswith("application/json"), "FR-2 content type"
    assert r.json() == [], "factory-empty service must list [] (FR-4, EB-10)"
    for path in ("/api/butiker/1", "/api/butiker/1/oppettider", "/api/butiker/1/undantag",
                 "/api/butiker/7/oppet?as_of=2026-01-05T07:00", "/api/butiker/7/vecka?vecka=2026-W02"):
        assert_err(srv.get(path), 404, ERR_BUTIK, "factory-empty route " + path)


def test_create_two_stores_ascending_ids(srv):
    """P-2 / FR-3, FR-4: server-assigned ascending ids from 1; GET lists ascending."""
    a = srv.post("/api/butiker", json={"namn": "Kolonialen"})
    assert a.status_code == 201, a.text
    assert a.json() == {"id": 1, "namn": "Kolonialen"}, "FR-3 exact 201 body"
    assert a.headers["Content-Type"].startswith("application/json")
    b = srv.post("/api/butiker", json={"namn": "Vaken Kiosk"})
    assert b.status_code == 201 and b.json() == {"id": 2, "namn": "Vaken Kiosk"}, "FR-3 second store id 2"
    lst = srv.get("/api/butiker")
    assert lst.status_code == 200
    assert lst.json() == [{"id": 1, "namn": "Kolonialen"}, {"id": 2, "namn": "Vaken Kiosk"}], "FR-4 ascending"


def test_duplicate_name_case_and_whitespace_insensitive(srv):
    """P-3 / FR-5: " kolonialen " collides with "Kolonialen" → byte-exact 409,
    nothing created; first spelling kept."""
    assert srv.post("/api/butiker", json={"namn": "Kolonialen"}).status_code == 201
    r = srv.post("/api/butiker", json={"namn": " kolonialen "})
    assert_err(r, 409, ERR_DUP, "FR-5 duplicate")
    lst = srv.get("/api/butiker")
    assert lst.json() == [{"id": 1, "namn": "Kolonialen"}], "FR-5 nothing created, first spelling stored as given"


def test_invalid_namn_rejected(srv):
    """P-4 / FR-6: missing / "" / "  " / non-string / unparseable body → 400 byte-exact."""
    for payload in ({}, {"namn": ""}, {"namn": "  "}, {"namn": 123}, {"namn": None}, {"anna": "x"}):
        r = srv.post("/api/butiker", json=payload)
        assert_err(r, 400, ERR_NAMN, "FR-6 namn={!r}".format(payload.get("namn", "<missing>")))
    r = srv.session.post(srv.base + "/api/butiker", data="{not json",
                         headers={"Content-Type": "application/json"}, timeout=10)
    assert_err(r, 400, ERR_NAMN, "FR-6 unparseable body")
    assert srv.get("/api/butiker").json() == [], "FR-6 nothing created"


def test_get_store_found_and_missing(srv):
    """P-5 / FR-4: GET known → {"id","namn"}; GET 999 → 404 "butik finns inte"."""
    srv.add_store("Kolonialen")
    r = srv.get("/api/butiker/1")
    assert r.status_code == 200 and r.json() == {"id": 1, "namn": "Kolonialen"}
    assert_err(srv.get("/api/butiker/999"), 404, ERR_BUTIK, "FR-4 unknown id")


def test_delete_store_204_and_ids_never_reused(srv):
    """P-6 / FR-7, FR-3: DELETE → 204 (no body); GET/DELETE after → 404;
    next created store gets the NEXT id (3), never the deleted one."""
    srv.add_store("Kolonialen")
    srv.add_store("Vaken Kiosk")
    d = srv.delete("/api/butiker/2")
    assert d.status_code == 204, "FR-7 expect 204 got {}".format(d.status_code)
    assert d.content == b"", "FR-2 204 must have no body"
    assert_err(srv.get("/api/butiker/2"), 404, ERR_BUTIK, "FR-7 deleted store gone")
    assert_err(srv.delete("/api/butiker/2"), 404, ERR_BUTIK, "FR-7 second DELETE is 404, not idempotent 204")
    c = srv.post("/api/butiker", json={"namn": "Ny Butik"})
    assert c.status_code == 201 and c.json()["id"] == 3, "FR-3 ids never reused after delete"


def test_store_check_runs_before_body_validation(srv):
    """P-22/FR-26 order on writes: badly formatted body on a nonexistent store
    still answers 404 "butik finns inte" (Q10 order)."""
    r = srv.put("/api/butiker/999/oppettider/måndag", json={"intervall": [{"fran": "7:00", "till": "99:99"}]})
    assert_err(r, 404, ERR_BUTIK, "FR-26 store before body (PUT)")
    r = srv.post("/api/butiker/999/undantag", json={"datum": "2026-02-30", "typ": "bad"})
    assert_err(r, 404, ERR_BUTIK, "FR-26 store before body (POST undantag)")


def test_unknown_routes_under_api(srv):
    """FR-25: unrecognized paths under /api/ → 404 "hittas inte" (store exists).

    NOTE-10 (screen NOTE-10, recorded ruling — suite behavior KEPT, not flipped):
    the split `/api/butiker/abc` → "hittas inte" vs `/api/butiker/0` → "butik
    finns inte" is a SUITE-LEVEL RULING the spec does not pin. FR-4's "any other
    id" is read as NUMERIC ids only; a non-numeric id segment is an unrecognized
    path under FR-25, not an unknown-but-parsable store id. A valid alternative
    implementation that parses the segment loosely and answers "butik finns
    inte" for /api/butiker/abc violates THIS suite although arguably not the
    spec; the ruling is frozen here deliberately (unambiguous split, id-shaped
    segment = digits).
    """
    srv.add_store("Kolonialen")
    for path in ("/api/", "/api/okänd", "/api/butiker/1/ovrrigt", "/api/butiker/1/undantag/1/del",
                 "/api/butiker/abc"):
        assert_err(srv.get(path), 404, ERR_HITTAS, "FR-25 " + path)
    # numeric-but-nonexistent id is an id, not an unknown path → FR-4 error (NOTE-10 split, see docstring)
    assert_err(srv.get("/api/butiker/0"), 404, ERR_BUTIK, "FR-4 id 0 is 'any other id'")


def test_cascade_after_store_delete(seeded):
    """P-26 / FR-7, EB-10: after DELETE store 1 every route under it 404s
    "butik finns inte" — template, exceptions, /oppet, /vecka — and GET list is []."""
    srv, sid, _ = seeded
    d = srv.delete("/api/butiker/1")
    assert d.status_code == 204
    assert_err(srv.get("/api/butiker/1"), 404, ERR_BUTIK, "P-26 store gone")
    assert_err(srv.get("/api/butiker/1/oppettider"), 404, ERR_BUTIK, "P-26 template cascade")
    assert_err(srv.get("/api/butiker/1/undantag"), 404, ERR_BUTIK, "P-26 exceptions cascade")
    assert_err(srv.get("/api/butiker/1/oppet?as_of=2026-01-06T09:30"), 404, ERR_BUTIK, "P-26 /oppet cascade")
    assert_err(srv.get("/api/butiker/1/vecka?vecka=2026-W02"), 404, ERR_BUTIK, "P-26 /vecka cascade")
    assert_err(srv.put("/api/butiker/1/oppettider/måndag", json={"intervall": []}), 404, ERR_BUTIK,
               "P-26 PUT on dead store")
    assert_err(srv.delete("/api/butiker/1/undantag/1"), 404, ERR_BUTIK, "P-26 exception delete on dead store")
    assert srv.get("/api/butiker").json() == [], "FR-7 store removed from list"
