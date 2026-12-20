"""Boot, factory-empty lists, the FR-2 dual path encoding, and unknown
routes. Covers FR-1, FR-2, A-1, E5, Q2."""

from conftest import ERR_NOT_FOUND, WORD_BOCKER_UTF8, WORD_FORSENING_UTF8, WORD_LAN_UTF8


def test_a1_boot_factory_empty_lists(srv):
    """Covers FR-1, FR-2, A-1, E5, Q2 — the service is up on 127.0.0.1
    within the pinned window (the fixture readiness poll proved it) and on a
    fresh DB file every list endpoint answers its byte-exact empty form:
    GET /api/böcker, GET /api/medlemmar and GET /api/lån are all exactly
    b"[]" with Content-Type application/json — the deterministic seed is
    EMPTY, no demo rows."""
    for path in ("/api/böcker", "/api/medlemmar", "/api/lån"):
        r = srv.get(path)
        assert r.status_code == 200, "A-1: {} got {}".format(path, r.status_code)
        srv.expect_json_ct(r)
        assert r.content == b"[]", \
            "A-1/E5: {} must answer byte-exact b\"[]\" on a fresh DB, got {!r}".format(path, r.content[:200])


def test_fr2_paths_accept_raw_utf8_and_percent_forms(srv):
    """Covers FR-2 — path segments containing å/ä/ö are accepted BOTH as raw
    UTF-8 bytes on the request line AND percent-encoded, naming the same
    route: the raw-UTF-8 GETs of /api/böcker, /api/lån and /api/försening
    answer 200 byte-identically to their percent forms; a POST on the RAW
    path /api/böcker creates (not 400/404!) and the created bok is visible
    on the percent-encoded GET of the same route."""
    # Raw request lines carrying the literal UTF-8 path bytes.
    st_raw, _, body_raw = srv.raw("GET", b"/api/" + WORD_BOCKER_UTF8)
    assert st_raw == 200, "FR-2: raw-UTF-8 GET /api/böcker got {}".format(st_raw)
    assert body_raw == b"[]", "FR-2: raw /api/böcker body {!r}".format(body_raw[:200])
    st_raw, _, body_raw = srv.raw("GET", b"/api/" + WORD_LAN_UTF8)
    assert st_raw == 200 and body_raw == b"[]", \
        "FR-2: raw GET /api/lån got {} body {!r}".format(st_raw, body_raw[:200])
    st_raw, _, body_raw = srv.raw("GET", b"/api/" + WORD_FORSENING_UTF8 + b"?as_of=2028-01-01")
    st_pct, _, body_pct = srv.raw("GET", b"/api/f%C3%B6rsening?as_of=2028-01-01")
    assert st_raw == 200 and st_pct == 200 and body_raw == body_pct, \
        "FR-2: raw vs percent /api/försening must be the same route: {} {!r} vs {} {!r}".format(
            st_raw, body_raw[:120], st_pct, body_pct[:120])

    # A POST on the raw path creates; the percent GET of the same route shows it.
    st_raw, _, body_raw = srv.raw("POST", b"/api/" + WORD_BOCKER_UTF8,
                                 b'{"titel": "Pem", "isbn": "978-0-00-000000-0", "exemplar": 1}')
    assert st_raw == 201, \
        "FR-2: POST on raw-UTF-8 /api/böcker must create (201), got {} body {!r}".format(st_raw, body_raw[:200])
    r = srv.get("/api/b%C3%B6cker")
    assert r.status_code == 200 and [b["id"] for b in r.json()] == [1], \
        "FR-2: percent GET must see the raw-path POST: {!r}".format(r.text[:200])


def test_fr2_unknown_api_routes_404(srv):
    """Covers FR-2 — an unrecognized path under /api/ returns 404 with the
    byte-exact body {"error": "hittas inte"}: a missing-accent lookalike
    (/api/bokar — not a route), a bogus route, an extra segment on /api/lån
    and on /api/försening. Body asserted parsed AND raw byte-exact."""
    pinned = b'{"error": "hittas inte"}'
    for path in ("/api/nope", "/api/bokar", "/api/lån/1/fel", "/api/försening/x",
                 "/api/böcker/1/bör"):
        r = srv.get(path)
        err = srv.expect_error(r, 404)
        assert err == ERR_NOT_FOUND, "FR-2: {} error {!r} != pinned".format(path, err)
        assert r.content == pinned, \
            "FR-2: {} body {!r} != byte-exact {!r}".format(path, r.content, pinned)
