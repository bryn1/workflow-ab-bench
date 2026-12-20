"""The endpoint table's negative half (FR-3/A-19/E9): any method+path not in
the table — unknown routes, trailing slashes, wrong verbs, GET on the
POST-only reset — answers 404 with the single-key error shape; routing
happens BEFORE body validation. Covers FR-3, FR-15, A-19, E9, Q8."""


def test_fr3_route_and_verb_matrix(srv):
    """Covers FR-3, A-19, E9, Q8 — anything not in the endpoint table is a
    404 with the FR-3 body: GET /api/nothing; GET /api/kvitton/ (trailing
    slash); GET /api/seed/reset (reset is POST-only); POST to the GET-only
    /api/kassan and /api/dagsslut; PUT/PATCH/DELETE on /api/kvitton and on
    an EXISTING row /api/kvitton/1 (append-only register — the only wipe is
    reset, so no edit verb exists even for a real id); HEAD/OPTIONS on a
    table path and on an unknown route (FIX-2 — the table verbs are GET and
    POST only; the stdlib 501 default for an unhandled verb is not the
    FR-3-pinned 404 class); POST /api/kvitton/1
    (path not in table — routing precedes body validation: a VALID sale body
    there still 404s, never records). GET /api/dagsslut WITHOUT datum is the
    defined route's 400 leg — pinned in test_dagsslut (FR-16), not a 404."""
    srv.sale(100, "kontant", "2026-05-01T09:00:00")  # make id 1 exist

    for path in ("/api/nothing", "/api/kvitton/", "/api/kvitton/1/",
                 "/api/seed/reset", "/api/seed", "/"):
        srv.expect_error(srv.get(path), 404)

    # Wrong verb on defined paths: 404, not 405 and not a silent success.
    srv.expect_error(srv.other("POST", "/api/kassan"), 404)
    srv.expect_error(srv.other("POST", "/api/dagsslut", json={"datum": "2026-05-01"}), 404)
    for verb in ("PUT", "PATCH", "DELETE"):
        srv.expect_error(srv.other(verb, "/api/kvitton"), 404)
        srv.expect_error(srv.other(verb, "/api/kvitton/1"), 404)
        srv.expect_error(srv.other(verb, "/api/seed/reset"), 404)

    # FIX-2 (FR-3 letter): "any verb other than the ones in the endpoint
    # table" — the table's verbs are GET/POST only — answers 404. A stdlib
    # http.server handler that defines just do_GET/do_POST answers 501 to
    # HEAD/OPTIONS by default: the spec pins the CLASS to 404, so the
    # stdlib default is an FR-3 violation, not a tolerated alternative.
    # HEAD must not carry a body (HTTP semantics), so its leg pins the
    # status class only — asserting a body there would punish a valid
    # implementation; OPTIONS may carry a body, so it gets the full FR-3
    # shape leg. Table path (/api/kvitton) AND a never-defined route both.
    r = srv.other("HEAD", "/api/kvitton")
    assert r.status_code == 404, \
        "FR-3/FIX-2: HEAD is not a table verb → 404 (stdlib 501 is not the pinned class), got {}".format(r.status_code)
    r = srv.other("HEAD", "/api/nothing")
    assert r.status_code == 404, \
        "FR-3/FIX-2: HEAD on a never-defined route → 404, got {}".format(r.status_code)
    srv.expect_error(srv.other("OPTIONS", "/api/kvitton"), 404)
    srv.expect_error(srv.other("OPTIONS", "/api/nothing"), 404)

    # Routing before validation: a fully valid sale body POSTed to the
    # undefined path /api/kvitton/1 must 404 and record nothing.
    r = srv.post("/api/kvitton/1", json={"typ": "försäljning", "belopp_ore": 1,
                                         "betalning": "kort", "ts": "2026-05-02T09:00:00"})
    srv.expect_error(r, 404)
    rows = srv.kvitton_json()
    assert len(rows) == 1 and rows[0]["id"] == 1, \
        "FR-3: a route-missed POST must never reach the ledger, got {!r}".format(rows)


def test_fr15_id_segment_matched_literally(srv):
    """Covers FR-15, A-16, E9 — the <id> segment is matched literally, never
    normalized: on a ledger with row 1 only, /api/kvitton/1 is 200 while
    "2" (unknown), "0", "007" (leading zeros are not 7), "-3", "abc", "1.5",
    "1e0", "one", "%20", "1;2", "" (trailing slash) and a beyond-any-row
    giant number are ALL 404 with FR-3 shape — a string that cannot name a
    positive decimal id cannot name anything."""
    row = srv.sale(100, "kontant", "2026-05-01T09:00:00").json()
    ok = srv.kvitto(1)
    assert ok.status_code == 200 and ok.json() == row

    for segment in ("2", "0", "007", "-3", "abc", "1.5", "1e0", "one",
                    "%20", "1;2", "999999999999999999999"):
        srv.expect_error(srv.kvitto(segment), 404)
    srv.expect_error(srv.kvitto(""), 404)          # trailing-slash route miss
    assert len(srv.kvitton_json()) == 1, "GET 404 legs must not mutate the ledger"
