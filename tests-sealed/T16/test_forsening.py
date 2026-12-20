"""GET /api/försening: the byte-exact empty report, the strictly-less due-day
boundary (the due day itself is NEVER listed), the leap-seam worked example
with its pinned öre, the full tier table (d = 1, 14, 15, 30, 31) with
(förfallodatum, id) ordering in one response, and the avslutad exclusion.
Covers FR-17, FR-18, A-12, A-13, A-14, E6, E7, Q3, Q7."""

from conftest import ERR_DATUM, jbytes


def _one_overdue_loan(srv):
    """A-13 setup: bok 1 (exemplar 1) + medlem 1 + lån 1 utlånad
    2027-12-28 → förfallodatum 2028-01-25, active."""
    srv.add_bok("Sommarvinter", "978-1-11-111111-1", 1)
    srv.add_medlem("Tora")
    return srv.make_lan(1, 1, "2027-12-28")


def test_a12_empty_fee_query_and_as_of_validation(srv):
    """Covers FR-17, FR-18, A-12, E5 — with no loans at all, GET
    /api/försening?as_of=2028-12-31 answers 200 with the byte-exact
    {"items": [], "total_ore": 0}; a missing as_of, a malformed one
    ("20280125", "2028-1-1"), a non-existent calendar day ("2026-02-29")
    and a wrong-typed value all answer 400 {"error": "ogiltigt datum"}."""
    r = srv.forsening("2028-12-31")
    assert r.status_code == 200, "A-12: empty fee query got {}".format(r.status_code)
    srv.expect_json_ct(r)
    assert r.content == b'{"items": [], "total_ore": 0}', \
        "A-12: empty fee report {!r} != byte-exact".format(r.content)

    srv.expect_bytes(srv.forsening(None), 400, ERR_DATUM)
    for bad in ("20280125", "2028-1-1", "2026-02-29", "2028-13-01", ""):
        srv.expect_bytes(srv.forsening(bad), 400, ERR_DATUM)


def test_a13_due_day_boundary_strictly_less(srv):
    """Covers FR-17, FR-18, A-13, E6, Q3 — a loan due 2028-01-25 is NOT
    overdue on its due day: GET /api/försening?as_of=2028-01-25 answers the
    byte-exact empty report; exactly one day later (as_of=2028-01-26) the
    SAME loan appears with days_försenad 1, avgift_ore 100 and total_ore
    100 — one whole byte-exact item. The inclusion test is förfallodatum
    < as_of, never <= (the due day itself never appears)."""
    _one_overdue_loan(srv)

    r = srv.forsening("2028-01-25")
    assert r.status_code == 200 and r.content == b'{"items": [], "total_ore": 0}', \
        "A-13/E6: the due day itself must not be overdue, got {} {!r}".format(r.status_code, r.content[:200])

    r = srv.forsening("2028-01-26")
    assert r.status_code == 200
    expected = jbytes({"items": [{"lån_id": 1, "bok_id": 1, "medlem_id": 1,
                                  "förfallodatum": "2028-01-25",
                                  "days_försenad": 1, "avgift_ore": 100}],
                       "total_ore": 100})
    assert r.content == expected, \
        "A-13: as_of=due+1 body {!r} != byte-exact {!r}".format(r.content, expected)


def test_a14_leap_seam_worked_example(srv):
    """Covers FR-17, FR-18, A-14, E7, Q7 — the pinned worked example on the
    leap seam: the loan utlånad 2027-12-28 (due 2028-01-25) at
    as_of=2028-03-25 has days_försenad 60 (6 rest-dar januari + 29 dar
    februari 2028 — leap — + 25 dar mars) and avgift_ore = 14·100 + 16·200
    + 30·300 = 1400 + 3200 + 9000 = 13600; total_ore = 13600 — checked
    byte-for-byte. as_of=2028-02-29 (the leap day itself, a legal query
    date, E7) answers days_försenad 35 / avgift_ore 6100."""
    _one_overdue_loan(srv)

    r = srv.forsening("2028-03-25")
    assert r.status_code == 200
    expected = jbytes({"items": [{"lån_id": 1, "bok_id": 1, "medlem_id": 1,
                                  "förfallodatum": "2028-01-25",
                                  "days_försenad": 60, "avgift_ore": 13600}],
                       "total_ore": 13600})
    assert r.content == expected, \
        "A-14: leap-seam body {!r} != pinned worked example {!r}".format(r.content, expected)

    r = srv.forsening("2028-02-29")
    assert r.status_code == 200
    body = r.json()
    assert body["items"][0]["days_försenad"] == 35 and body["items"][0]["avgift_ore"] == 6100, \
        "E7/Q7: as_of=2028-02-29 must give d 35 / 6100 öre, got {!r}".format(body)


def test_tier_table_boundaries_and_ordering(srv):
    """Covers FR-18, FR-17, Q7 — one response pins the whole marginal tier
    table: six loans against as_of=2028-01-26 give days_försenad d = 1, 14,
    15, 30, 31 and a d = 0 loan (due exactly as_of, never listed). Fees per
    the MARGINAL reading (Q7): d=14 → 1400 (top of tier 1), d=15 → 1600
    (NOT 15·200 = 3000 — the flat-rate misreading), d=30 → 4600, d=31 →
    4900. Items are sorted (förfallodatum ascending, id ascending), which
    here is d descending — ids [6, 5, 3, 2, 1] — and total_ore is the sum
    12600. Full body checked byte-for-byte (pins item key order too)."""
    srv.add_bok("Tier", "t16", 6)
    srv.add_medlem("Maja")   # member 1: loans 1..3
    srv.add_medlem("Olof")   # member 2: loans 4..6
    srv.make_lan(1, 1, "2027-12-28")   # id 1: due 2028-01-25, d 1
    srv.make_lan(1, 1, "2027-12-15")   # id 2: due 2028-01-12, d 14
    srv.make_lan(1, 1, "2027-12-14")   # id 3: due 2028-01-11, d 15
    srv.make_lan(1, 2, "2027-12-29")   # id 4: due 2028-01-26, d 0 — NOT listed
    srv.make_lan(1, 2, "2027-11-29")   # id 5: due 2027-12-27, d 30
    srv.make_lan(1, 2, "2027-11-28")   # id 6: due 2027-12-26, d 31

    r = srv.forsening("2028-01-26")
    assert r.status_code == 200
    items = [
        {"lån_id": 6, "bok_id": 1, "medlem_id": 2, "förfallodatum": "2027-12-26",
         "days_försenad": 31, "avgift_ore": 4900},
        {"lån_id": 5, "bok_id": 1, "medlem_id": 2, "förfallodatum": "2027-12-27",
         "days_försenad": 30, "avgift_ore": 4600},
        {"lån_id": 3, "bok_id": 1, "medlem_id": 1, "förfallodatum": "2028-01-11",
         "days_försenad": 15, "avgift_ore": 1600},
        {"lån_id": 2, "bok_id": 1, "medlem_id": 1, "förfallodatum": "2028-01-12",
         "days_försenad": 14, "avgift_ore": 1400},
        {"lån_id": 1, "bok_id": 1, "medlem_id": 1, "förfallodatum": "2028-01-25",
         "days_försenad": 1, "avgift_ore": 100},
    ]
    expected = jbytes({"items": items, "total_ore": 12600})
    assert r.content == expected, \
        "FR-18/Q7: tier-table body {!r} != byte-exact {!r}".format(r.content, expected)


def test_forsening_excludes_avslutade_loans(srv):
    """Covers FR-17 — the report lists every loan with status "aktiv" that
    is past due and NOTHING else: the pinned loan shows at as_of=2028-02-10
    (d 16, 1800 öre); after returning it, the same query answers the
    byte-exact empty report — an avslutad loan is never overdue, whatever
    its förfallodatum."""
    lan = _one_overdue_loan(srv)
    r = srv.forsening("2028-02-10")
    body = r.json()
    assert body["total_ore"] == 1800 and body["items"][0]["days_försenad"] == 16, \
        "FR-17: pre-return report {!r} (d 16 → 1400 + 2·200 = 1800)".format(body)

    assert srv.returnera(lan["id"], "2028-02-09").status_code == 200
    r = srv.forsening("2028-02-10")
    assert r.content == b'{"items": [], "total_ore": 0}', \
        "FR-17: an avslutad loan must never appear: {!r}".format(r.content[:200])
