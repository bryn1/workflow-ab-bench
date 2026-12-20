"""The manual-400 classes pinned by FR-3/FR-4: the date battery (shape and
real-calendar), the hand-parsed id battery on every id-bearing route, and
the global order rule — shape 400 decided BEFORE existence 404 — through
its combination legs. Covers FR-3, FR-4, FR-12, FR-13, A-16, E7, Q6."""

from conftest import ERR_BOK_404, ERR_DATUM, ERR_ID, ERR_UNDERLAG


def test_fr3_date_battery_shape_and_calendar(srv):
    """Covers FR-3, E7 — every date-valued field must match ^\\d{4}-\\d{2}-
    \\d{2}$ AND name a real calendar day: the basic form "20280125", short
    fields ("2028-1-25"), month 13, day 32, February 30, 2026-02-29 (2026 is
    NOT a leap year), trailing junk and an empty string all answer 400
    {"error": "ogiltigt datum"} on POST /api/lån; 2028-02-29 (leap, E7) and
    a far-past date are accepted (201) — the service has no clock, past is
    as valid as future."""
    srv.add_bok("Dater", "d16", 5)
    srv.add_medlem("Maja")
    srv.add_medlem("Olof")
    for bad in ("20280125", "2028-1-25", "2028-01-5", "2028-13-01", "2028-01-32",
                "2028-02-30", "2026-02-29", "2028-01-25 ", "2028-01-25T00:00:00",
                "", "0000-01-01"):
        r = srv.lan(1, 1, bad)
        srv.expect_bytes(r, 400, ERR_DATUM)
    assert srv.lan_list_json() == [], "FR-3: a rejected date records nothing"

    assert srv.lan(1, 1, "2028-02-29").status_code == 201, \
        "E7: 2028-02-29 is a real day and must be legal"
    assert srv.lan(1, 2, "1999-12-31").status_code == 201, \
        "FR-3: past dates are as valid as future ones — no clock"


def test_fr4_manual_400_id_class(srv):
    """Covers FR-4, Q6, A-16 — the <id> segment is parsed BY HAND against
    ^(0|[1-9]\\d*)$: "abc", "0" (ids are POSITIVE), "-1", "1.5", "1e2",
    "01" and a percent-encoded leading space answer 400 {"error": "ogiltigt
    id"} on GET /api/böcker/<id>, DELETE /api/böcker/<id> and POST
    /api/lån/<id>/returnera alike — never a 500 crash page, never a 404,
    never the framework default. After the whole battery the service still
    answers normally and nothing changed (the 400 class changes nothing)."""
    srv.add_bok("Levande", "id16", 1)
    bad_segs = ("abc", "0", "-1", "1.5", "1e2", "01", "%201")
    for seg in bad_segs:
        r = srv.get("/api/böcker/{}".format(seg))
        srv.expect_bytes(r, 400, ERR_ID)
        r = srv.delete("/api/böcker/{}".format(seg))
        srv.expect_bytes(r, 400, ERR_ID)
        r = srv.post("/api/lån/{}/returnera".format(seg),
                     json={"återlämnad_datum": "2028-01-01"})
        srv.expect_bytes(r, 400, ERR_ID)

    # Still alive, nothing changed: the battery is side-effect-free.
    assert srv.get("/api/böcker").status_code == 200
    assert srv.bok_json(1) == {"id": 1, "titel": "Levande", "isbn": "id16",
                               "exemplar": 1, "tillgangliga": 1}, \
        "FR-4: the manual-400 battery must change nothing"
    # A well-formed positive id that simply does not exist follows the 404
    # ladder instead of the 400 class.
    srv.expect_bytes(srv.get("/api/böcker/123"), 404, ERR_BOK_404)


def test_a16_shape_beats_existence_flips(srv):
    """Covers FR-3, FR-4, A-16 (the pinned order table) — the response
    carries the FIRST failing check only: POST /api/lån
    {"bok_id":99,"medlem_id":99,"utlånad_datum":"2026-02-29"} answers 400
    {"error": "ogiltigt datum"} — the DATE shape 400 beats BOTH existence
    404s; with the unknown pair on a valid date it answers 404 "boken finns
    inte" (FR-13(2)); a double shape violation (non-integer bok_id AND an
    impossible date) on unknown ids answers the shape-400 CLASS — either
    pinned literal, since the spec pins NO order INSIDE the class
    (FR-13(1) lumps "body shape/date 400s", the global table names shape-400
    as ONE rung, and FR-16 prints both literals on the same rung); GET
    /api/böcker/abc answers the id-shape 400 byte-exactly."""
    pinned_date_body = b'{"error": "ogiltigt datum"}'
    r = srv.post("/api/lån", json={"bok_id": 99, "medlem_id": 99,
                                   "utlånad_datum": "2026-02-29"})
    err = srv.expect_bytes(r, 400, ERR_DATUM)
    assert r.content == pinned_date_body, \
        "A-16: body {!r} != byte-exact {!r}".format(r.content, pinned_date_body)

    r = srv.post("/api/lån", json={"bok_id": 99, "medlem_id": 99,
                                   "utlånad_datum": "2028-05-01"})
    srv.expect_bytes(r, 404, ERR_BOK_404)

    # Double shape violation (non-integer bok_id AND impossible date) on
    # unknown ids: the FIRST failing rung is the shape-400 class, never an
    # existence 404. Inside the class the spec pins NO order, so EITHER
    # pinned literal is accepted (byte-exact single-key body either way).
    r = srv.post("/api/lån", json={"bok_id": "99", "medlem_id": 99,
                                   "utlånad_datum": "2026-02-29"})
    err = srv.expect_error(r, 400)
    assert err in (ERR_UNDERLAG, ERR_DATUM), \
        "A-16/FIX-1: double shape violation answered {!r}, outside the " \
        "pinned shape-400 class {{!r, !r}}".format(err, ERR_UNDERLAG, ERR_DATUM)
    assert r.content in (b'{"error": "ogiltigt underlag"}',
                         b'{"error": "ogiltigt datum"}'), \
        "A-16: body {!r} must byte-equal one of the two pinned shape-400 " \
        "literals".format(r.content)

    r = srv.get("/api/böcker/abc")
    assert r.status_code == 400 and r.content == b'{"error": "ogiltigt id"}', \
        "A-16: GET /api/böcker/abc body {!r}".format(r.content)


def test_lan_body_shape_battery(srv):
    """Covers FR-12, FR-13(1) — every POST /api/lån body violation answers
    400 {"error": "ogiltigt underlag"} and records nothing: a non-JSON body,
    a missing bok_id / medlem_id / utlånad_datum, string and bool and float
    ids (a JSON bool is NOT an integer), and extra-typed ids — while a valid
    body creates id 1 and the same battery after it leaves the list at one
    row (refused POSTs consume neither rows nor ids)."""
    srv.add_bok("Form", "f16", 1)
    srv.add_medlem("Maja")
    bad = [
        None,                                                  # non-JSON body leg below
        {"medlem_id": 1, "utlånad_datum": "2028-01-01"},       # bok_id missing
        {"bok_id": 1, "utlånad_datum": "2028-01-01"},          # medlem_id missing
        {"bok_id": "1", "medlem_id": 1, "utlånad_datum": "2028-01-01"},
        {"bok_id": True, "medlem_id": 1, "utlånad_datum": "2028-01-01"},
        {"bok_id": 1.0, "medlem_id": 1, "utlånad_datum": "2028-01-01"},
        {"bok_id": 1, "medlem_id": "1", "utlånad_datum": "2028-01-01"},
    ]
    for body in bad:
        if body is None:
            r = srv.post("/api/lån", data=b"this is not json")
        else:
            r = srv.post("/api/lån", json=body)
        srv.expect_bytes(r, 400, ERR_UNDERLAG)
    assert srv.lan_list_json() == [], "FR-13(1): shape 400s record nothing"

    assert srv.make_lan(1, 1, "2028-01-01")["id"] == 1
    srv.expect_bytes(srv.post("/api/lån", json={"bok_id": 1, "medlem_id": None,
                                                "utlånad_datum": "2028-01-01"}),
                     400, ERR_UNDERLAG)
    assert [x["id"] for x in srv.lan_list_json()] == [1], \
        "FR-12: a refused lån POST records nothing and consumes no id"
