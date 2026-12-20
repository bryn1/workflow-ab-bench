"""Monthly statements: pinned worked-example bodies, as_of visibility, open
sessions, month attribution, empty statements, parameter errors. Covers
FR-22..FR-26, EB-7, EB-8, and the Q6/Q7 rulings."""

import pytest


@pytest.fixture()
def timeline(seeded):
    """Seeded state + the spec's worked example (steps 1–15) replayed with
    every pinned step result asserted inside Rota.run_timeline()."""
    srv, g = seeded
    srv.run_timeline()
    return srv, g


def test_worked_example_timeline_verbatim(seeded):
    """Covers the spec §Data worked example (steps 1–15 incl. step 3's pinned
    capacity refusal), FR-14/FR-18/FR-19 minutes derivation per line
    (20→0, 15→0, 150→30, 840→95, 30→0, 121→30, 2220→95) and the spec's
    final mid-check — all asserted step by step by run_timeline()."""
    srv, g = seeded
    srv.run_timeline()  # asserts every pinned step + garage-1 mid/final checks


def test_fr22_statement_full_body_after_timeline(timeline):
    """Covers FR-22, FR-23, FR-25 — spec statement table row 1 verbatim:
    ABC123 / 2026-03 / as_of 2026-04-01T00:00:00 bills three sessions in
    ascending entry order with exact per-session shapes, totals
    150+840+121=1111 min and 30+95+30=155 SEK, open null, and the request's
    plate/month/as_of echoed."""
    srv, g = timeline
    r = srv.statement("ABC123", "2026-03", "2026-04-01T00:00:00")
    assert r.status_code == 200
    srv.expect_json_ct(r)
    assert r.json() == {
        "plate": "ABC123", "month": "2026-03", "as_of": "2026-04-01T00:00:00",
        "sessions": [
            {"entry_ts": "2026-03-02T08:15:00", "exit_ts": "2026-03-02T10:45:00",
             "minutes": 150, "fee_sek": 30},
            {"entry_ts": "2026-03-05T18:00:00", "exit_ts": "2026-03-06T08:00:00",
             "minutes": 840, "fee_sek": 95},
            {"entry_ts": "2026-03-10T14:00:00", "exit_ts": "2026-03-10T16:01:00",
             "minutes": 121, "fee_sek": 30},
        ],
        "total_minutes": 1111, "total_fee_sek": 155, "open": None,
    }, "FR-22/FR-23: statement body differs from the pinned table row"


def test_fr24_as_of_hides_later_events(timeline):
    """Covers FR-24, spec statement table row 2 — as_of 2026-03-04T12:00:00
    makes every event after it invisible: only the 03-02 session is billed
    (150 min / 30 SEK); the 03-05+ sessions do not exist for this statement
    and open is null."""
    srv, g = timeline
    r = srv.statement("ABC123", "2026-03", "2026-03-04T12:00:00")
    assert r.status_code == 200
    assert r.json() == {
        "plate": "ABC123", "month": "2026-03", "as_of": "2026-03-04T12:00:00",
        "sessions": [
            {"entry_ts": "2026-03-02T08:15:00", "exit_ts": "2026-03-02T10:45:00",
             "minutes": 150, "fee_sek": 30},
        ],
        "total_minutes": 150, "total_fee_sek": 30, "open": None,
    }, "FR-24: visibility cutoff not applied (spec table row 2)"


def test_fr24_open_session_shape(timeline):
    """Covers FR-24, FR-25, spec statement table row 4 — DEF456 / 2026-03 at
    as_of 2026-04-01T00:00:00: its April exit is invisible, so the session
    entered 2026-03-31T20:00:00 shows up ONLY under "open" as
    {"entry_ts": ...} (that exact shape, no other keys), contributes nothing
    to the totals, and the closed March session alone gives 15 min / 0 SEK."""
    srv, g = timeline
    r = srv.statement("DEF456", "2026-03", "2026-04-01T00:00:00")
    assert r.status_code == 200
    body = r.json()
    assert body["sessions"] == [
        {"entry_ts": "2026-03-02T09:30:00", "exit_ts": "2026-03-02T09:45:00",
         "minutes": 15, "fee_sek": 0},
    ]
    assert body["open"] == {"entry_ts": "2026-03-31T20:00:00"}, \
        'FR-24: open must be exactly {"entry_ts": ...}, got {!r}'.format(body["open"])
    assert body["total_minutes"] == 15 and body["total_fee_sek"] == 0, \
        "FR-24/FR-25: an open session contributes nothing to totals"


def test_fr24_open_session_no_exit_recorded(srv, seeded):
    """Covers FR-24, Q6 — the canonical parked-now case: a plate whose session
    has NO exit recorded at all (entry ≤ as_of, exit absent) must be reported
    under "open" as exactly {"entry_ts": ...}, with sessions [] and both
    totals zeroed. An impl that crashes or answers open null on a missing
    exit is caught here (screen FIX-2)."""
    srv, g = seeded
    g2 = g["g2"]
    srv.register(g2, "OPEN01", "Eva")
    assert srv.entry("OPEN01", "2026-03-10T09:00:00").status_code == 201
    r = srv.statement("OPEN01", "2026-03", "2026-03-20T00:00:00")
    assert r.status_code == 200
    srv.expect_json_ct(r)
    assert r.json() == {
        "plate": "OPEN01", "month": "2026-03", "as_of": "2026-03-20T00:00:00",
        "sessions": [], "total_minutes": 0, "total_fee_sek": 0,
        "open": {"entry_ts": "2026-03-10T09:00:00"},
    }, 'FR-24: entry with no recorded exit must surface exactly as {"entry_ts": ...}'


def test_fr23_cross_month_billed_at_exit(timeline):
    """Covers FR-23, EB-7, Q6, spec statement table rows 3+5 — the stay
    entered 2026-03-31 and exited 2026-04-02T09:00:00 is billed to APRIL
    (2220 min / 95 SEK, exit's month rules), while the same statement's
    March view never shows it; XYZ789's March view has both short sessions
    (20→0, 30→0; totals 50 min / 0 SEK, open null)."""
    srv, g = timeline
    apr = srv.statement("DEF456", "2026-04", "2026-04-03T00:00:00")
    assert apr.status_code == 200
    assert apr.json() == {
        "plate": "DEF456", "month": "2026-04", "as_of": "2026-04-03T00:00:00",
        "sessions": [
            {"entry_ts": "2026-03-31T20:00:00", "exit_ts": "2026-04-02T09:00:00",
             "minutes": 2220, "fee_sek": 95},
        ],
        "total_minutes": 2220, "total_fee_sek": 95, "open": None,
    }, "FR-23: cross-month session must bill to the exit's month with its March entry shown"

    xyz = srv.statement("XYZ789", "2026-03", "2026-04-01T00:00:00")
    assert xyz.status_code == 200
    assert xyz.json() == {
        "plate": "XYZ789", "month": "2026-03", "as_of": "2026-04-01T00:00:00",
        "sessions": [
            {"entry_ts": "2026-03-02T09:00:00", "exit_ts": "2026-03-02T09:20:00",
             "minutes": 20, "fee_sek": 0},
            {"entry_ts": "2026-03-10T10:00:00", "exit_ts": "2026-03-10T10:30:00",
             "minutes": 30, "fee_sek": 0},
        ],
        "total_minutes": 50, "total_fee_sek": 0, "open": None,
    }, "spec statement table row 3 (XYZ789) violated"


def test_fr26_month_boundary_and_as_of_inclusive(srv, seeded):
    """Covers EB-7, FR-23, FR-24 — an exit at 2026-03-31T23:59:59 bills to
    2026-03 (never April) and is INCLUDED when as_of equals that exact
    second (at-or-before rule); one second earlier the exit is invisible and
    the session shows under open instead; the next stay, entered exactly at
    2026-04-01T00:00:00, bills to 2026-04. (Garage 2, capacity 1, one plate.)"""
    srv, g = seeded
    g2 = g["g2"]
    srv.register(g2, "MBND01", "Bo")

    assert srv.entry("MBND01", "2026-03-31T23:00:00").status_code == 201
    x = srv.exit_plate("MBND01", "2026-03-31T23:59:59")
    assert x.status_code == 201 and x.json()["minutes"] == 59 and x.json()["fee_sek"] == 15, \
        "3599 s must floor to 59 min → 15 SEK, got {!r}".format(x.json())

    # as_of exactly at the exit: billed in March, totals non-zero.
    hit = srv.statement("MBND01", "2026-03", "2026-03-31T23:59:59")
    assert hit.status_code == 200
    assert hit.json()["sessions"] == [
        {"entry_ts": "2026-03-31T23:00:00", "exit_ts": "2026-03-31T23:59:59",
         "minutes": 59, "fee_sek": 15},
    ], "EB-7: as_of exactly at the exit must include it (at-or-before)"
    assert hit.json()["total_minutes"] == 59 and hit.json()["total_fee_sek"] == 15

    # One second earlier: exit invisible → session is OPEN, totals zeroed.
    miss = srv.statement("MBND01", "2026-03", "2026-03-31T23:59:58")
    assert miss.status_code == 200
    assert miss.json() == {
        "plate": "MBND01", "month": "2026-03", "as_of": "2026-03-31T23:59:58",
        "sessions": [], "total_minutes": 0, "total_fee_sek": 0,
        "open": {"entry_ts": "2026-03-31T23:00:00"},
    }, "FR-24: exit one second after as_of must be invisible and the session open"

    # April statement sees nothing of the March-exited stay.
    apr_empty = srv.statement("MBND01", "2026-04", "2026-04-30T23:59:59")
    assert apr_empty.json()["sessions"] == [] and apr_empty.json()["open"] is None, \
        "EB-7: exit at 23:59:59 bills to March, April must stay empty"

    # Next stay starts exactly at the month edge → billed to April.
    assert srv.entry("MBND01", "2026-04-01T00:00:00").status_code == 201
    assert srv.exit_plate("MBND01", "2026-04-01T00:30:00").status_code == 201
    apr = srv.statement("MBND01", "2026-04", "2026-04-01T00:30:00")
    assert apr.json()["sessions"] == [
        {"entry_ts": "2026-04-01T00:00:00", "exit_ts": "2026-04-01T00:30:00",
         "minutes": 30, "fee_sek": 0},
    ], "EB-7: exit at 2026-04-01T00:00:00+ bills to 2026-04"


def test_eb7_exact_midnight_exit_bills_april(srv, seeded):
    """Covers the LITERAL EB-7 second (screen FIX-3) — an exit at exactly
    2026-04-01T00:00:00 bills to 2026-04, never to 2026-03: the March view
    stays zeroed (open null, session closed at the cutoff) and the April view
    at as_of exactly that exit includes it (at-or-before). The 23:59:59 second
    and the inclusive-as_of rule are leged by
    test_fr26_month_boundary_and_as_of_inclusive; this pins the midnight
    second itself, where a < vs <= off-by-one in month attribution flips."""
    srv, g = seeded
    g2 = g["g2"]
    srv.register(g2, "MBND02", "Bo")
    assert srv.entry("MBND02", "2026-03-31T23:30:00").status_code == 201
    x = srv.exit_plate("MBND02", "2026-04-01T00:00:00")
    assert x.status_code == 201 and x.json()["minutes"] == 30 and x.json()["fee_sek"] == 0, \
        "30-min stay ending exactly at midnight → 30 min / 0 SEK, got {!r}".format(x.json())

    mar = srv.statement("MBND02", "2026-03", "2026-04-01T00:00:00")
    assert mar.status_code == 200
    assert mar.json() == {
        "plate": "MBND02", "month": "2026-03", "as_of": "2026-04-01T00:00:00",
        "sessions": [], "total_minutes": 0, "total_fee_sek": 0, "open": None,
    }, "EB-7: exit at 2026-04-01T00:00:00 bills to April — March must stay zeroed"

    apr = srv.statement("MBND02", "2026-04", "2026-04-01T00:00:00")
    assert apr.status_code == 200
    assert apr.json() == {
        "plate": "MBND02", "month": "2026-04", "as_of": "2026-04-01T00:00:00",
        "sessions": [
            {"entry_ts": "2026-03-31T23:30:00", "exit_ts": "2026-04-01T00:00:00",
             "minutes": 30, "fee_sek": 0},
        ],
        "total_minutes": 30, "total_fee_sek": 0, "open": None,
    }, "EB-7: exit exactly at 2026-04-01T00:00:00 bills to 2026-04"


def test_fr25_empty_statement_is_zeroed_200(srv, seeded):
    """Covers FR-25, EB-8, Q7 — nothing billed is a 200 with the full zeroed
    shape (sessions [], both totals 0, open null), never a 404 — even when
    as_of predates everything, and with a lowercase plate query the echo
    carries the normalized form."""
    srv, g = seeded
    r = srv.statement("abc123", "2026-03", "2026-02-01T00:00:00")  # before any event
    assert r.status_code == 200, "FR-25: an empty statement is not an error"
    srv.expect_json_ct(r)
    assert r.json() == {
        "plate": "ABC123", "month": "2026-03", "as_of": "2026-02-01T00:00:00",
        "sessions": [], "total_minutes": 0, "total_fee_sek": 0, "open": None,
    }, "FR-25/FR-22: zeroed statement shape (normalized plate echo) violated"


def test_fr26_statement_error_legs(srv, seeded):
    """Covers FR-26, EB-8, EB-3, EB-4 — 400 for month "2026-13" and "2026-3"
    (regex ^\\d{4}-(0[1-9]|1[0-2])$), for a missing month (absent does not
    match the regex — screen FIX-1), for a missing as_of (no default — the
    service has no clock, Q1), and for every EB-3 malformed as_of shape
    including non-leap 2026-02-29; 400 for a missing or malformed plate
    ("A", internal space, "ÖPN123" — unicode is outside the plate alphabet);
    404 for a well-formed but unregistered plate. A 4-digit year of any
    value is accepted."""
    srv, g = seeded
    asof = "2026-04-01T00:00:00"

    for bad_month in ("2026-13", "2026-3", "26-03", "2026-00", "abcd-ef"):
        srv.expect_error(srv.statement("ABC123", bad_month, asof), 400)

    no_month = srv.get("/api/statement", params={"plate": "ABC123", "as_of": asof})
    srv.expect_error(no_month, 400)  # FIX-1: missing month is 400 too (FR-26/EB-8)

    no_asof = srv.get("/api/statement", params={"plate": "ABC123", "month": "2026-03"})
    srv.expect_error(no_asof, 400)  # EB-8: missing as_of, no default exists

    for bad_asof in ("2026-03-02 08:15", "2026-03-02T08:15", "2026-03-02T08:15:00Z",
                     "2026-02-29T00:00:00"):
        srv.expect_error(srv.statement("ABC123", "2026-03", bad_asof), 400)  # EB-3 leg

    no_plate = srv.get("/api/statement", params={"month": "2026-03", "as_of": asof})
    srv.expect_error(no_plate, 400)
    for bad_plate in ("A", "ABC 123", "ÖPN123", "ABCDEFGHIJKL"):
        srv.expect_error(srv.statement(bad_plate, "2026-03", asof), 400)  # EB-4

    srv.expect_error(srv.statement("NOSUCH99", "2026-03", asof), 404)  # valid, unregistered

    # Any 4-digit year is accepted per FR-26 (a registered plate → 200 zeroed).
    ok = srv.statement("ABC123", "1999-12", "2026-04-01T00:00:00")
    assert ok.status_code == 200 and ok.json()["month"] == "1999-12"

    # Extra query parameters are ignored: the padded call answers with the
    # body of the clean call, verbatim (FR-26).
    clean = srv.statement("ABC123", "2026-03", asof)
    assert clean.status_code == 200
    padded = srv.statement("ABC123", "2026-03", asof, extra="x", foo="1")
    assert padded.status_code == 200 and padded.json() == clean.json(), \
        "FR-26: extra query params must be ignored"
