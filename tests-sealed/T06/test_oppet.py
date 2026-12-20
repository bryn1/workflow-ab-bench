"""/oppet: half-open boundaries, precedence, source citation, validation.

Rows: P-16, P-18, P-19, P-20, P-21, P-22; EB-1..EB-4, EB-8; FR-18..FR-22, FR-26.
Uses the spec seed (§Data and seed hooks) and worked example C derivations.
"""

from conftest import ERR_AS_OF, ERR_BUTIK, assert_err


def _oppet(srv, sid, as_of):
    r = srv.get("/api/butiker/{}/oppet?as_of={}".format(sid, as_of))
    assert r.status_code == 200, "as_of={}: expected 200, got {} {!r}".format(as_of, r.status_code, r.text[:200])
    return r.json()


def test_boundary_instants_half_open(seeded):
    """P-16 / FR-18, EB-1: as_of == fran → OPEN; as_of == till → CLOSED
    (half-open [fran, till) at both ends); 24:00-till means open through 23:59."""
    srv, sid, _ = seeded
    r = _oppet(srv, sid, "2026-01-05T07:00")     # måndag merged 07:00–18:00
    assert r == {"butik_id": sid, "as_of": "2026-01-05T07:00", "oppet": True,
                 "regel": {"kalla": "mall", "veckodag": "måndag",
                           "intervall": {"fran": "07:00", "till": "18:00"}}}, "FR-18/FR-21 fran instant"
    r = _oppet(srv, sid, "2026-01-05T18:00")
    assert r == {"butik_id": sid, "as_of": "2026-01-05T18:00", "oppet": False,
                 "regel": {"kalla": "stängd", "veckodag": "måndag"}}, "FR-18/EB-1 till instant is CLOSED"
    # "24:00" exclusive end: the whole-day exception is open at 23:59 (EB-1)
    r = _oppet(srv, sid, "2026-01-03T23:59")
    assert r["oppet"] is True and r["regel"]["intervall"] == {"fran": "00:00", "till": "24:00"}, \
        "EB-1 open through 23:59 with 24:00 end"


def test_merged_interval_reported_not_stored_fragment(seeded):
    """P-16/FR-21: inside BOTH stored fragments (11:45 on merged 07:00–18:00),
    the reported intervall is the MERGED interval, never a stored fragment."""
    srv, sid, _ = seeded
    r = _oppet(srv, sid, "2026-01-05T11:45")
    assert r["oppet"] is True
    assert r["regel"] == {"kalla": "mall", "veckodag": "måndag",
                          "intervall": {"fran": "07:00", "till": "18:00"}}, "FR-21 merged, not fragment"


def test_stängd_exception_governs_and_deleting_restores_template(seeded):
    """P-18 / FR-20 rule 1, FR-21, EB-3: stängd replaces the template entirely;
    /vecka reports intervall [] with the undantag object; after DELETE the
    template instantly governs again (Q9)."""
    srv, sid, _ = seeded
    r = _oppet(srv, sid, "2026-01-06T09:30")     # tisdag template 09:00–17:00, stängd id 1
    assert r == {"butik_id": sid, "as_of": "2026-01-06T09:30", "oppet": False,
                 "regel": {"kalla": "undantag", "id": 1, "datum": "2026-01-06", "typ": "stängd"}}, \
        "FR-20/FR-21 closed-by-exception shape"
    dag = {d["datum"]: d for d in srv.get("/api/butiker/1/vecka?vecka=2026-W02").json()["dagar"]}["2026-01-06"]
    assert dag["intervall"] == [] and dag["undantag"] == {"id": 1, "datum": "2026-01-06", "typ": "stängd",
                                                          "fran": None, "till": None}, "P-18 /vecka side"
    assert srv.delete("/api/butiker/1/undantag/1").status_code == 204
    r = _oppet(srv, sid, "2026-01-06T09:30")
    assert r["oppet"] is True and r["regel"]["kalla"] == "mall" and \
        r["regel"]["intervall"] == {"fran": "09:00", "till": "17:00"}, "EB-3 template restored after delete"


def test_source_precedence_on_merged_day(seeded):
    """P-19 / FR-20 rules 3–4, EB-4: instant inside exception AND merged set →
    kalla "undantag" (typ öppen); instant only in the template part of the
    merged interval → kalla "mall"; reported intervall is merged either way."""
    srv, sid, _ = seeded
    r = _oppet(srv, sid, "2026-01-09T17:15")     # fredag 09–17 + öppen 17–21 merged 09:00–21:00
    assert r == {"butik_id": sid, "as_of": "2026-01-09T17:15", "oppet": True,
                 "regel": {"kalla": "undantag", "id": 2, "datum": "2026-01-09", "typ": "öppen",
                           "intervall": {"fran": "09:00", "till": "21:00"}}}, "FR-20 rule 3 / EB-4"
    r = _oppet(srv, sid, "2026-01-09T12:00")     # in merged set, outside exception
    assert r["oppet"] is True
    assert r["regel"] == {"kalla": "mall", "veckodag": "fredag",
                          "intervall": {"fran": "09:00", "till": "21:00"}}, "FR-20 rule 4 source mall"


def test_closed_by_template_shapes(seeded):
    """P-20 / FR-20 rule 5, FR-21: empty-template day and exception-till instant
    both report {"kalla":"stängd","veckodag":…} — the non-governing exception
    is NOT cited."""
    srv, sid, _ = seeded
    r = _oppet(srv, sid, "2026-01-04T12:00")     # söndag, no exception, template []
    assert r == {"butik_id": sid, "as_of": "2026-01-04T12:00", "oppet": False,
                 "regel": {"kalla": "stängd", "veckodag": "söndag"}}, "FR-21 closed-by-template shape"
    r = _oppet(srv, sid, "2026-01-11T13:00")     # söndag, öppen 08–13, as_of == exception till
    assert r == {"butik_id": sid, "as_of": "2026-01-11T13:00", "oppet": False,
                 "regel": {"kalla": "stängd", "veckodag": "söndag"}}, "P-20/Q3 exception not cited when not governing"


def test_open_by_exception_beyond_template(seeded):
    """P-21 / FR-13, FR-20, FR-21: open-by-exception on a closed sunday cites
    the exception with its (merged) interval; whole-day normalized exception
    reports {00:00, 24:00}."""
    srv, sid, _ = seeded
    r = _oppet(srv, sid, "2026-01-11T08:00")     # == exception fran → open
    assert r == {"butik_id": sid, "as_of": "2026-01-11T08:00", "oppet": True,
                 "regel": {"kalla": "undantag", "id": 3, "datum": "2026-01-11", "typ": "öppen",
                           "intervall": {"fran": "08:00", "till": "13:00"}}}, "P-21/FR-21 open by exception"
    r = _oppet(srv, sid, "2026-01-03T02:00")     # whole-day öppen (normalized)
    assert r["oppet"] is True
    assert r["regel"] == {"kalla": "undantag", "id": 5, "datum": "2026-01-03", "typ": "öppen",
                          "intervall": {"fran": "00:00", "till": "24:00"}}, "P-21 normalized full-day"


def test_as_of_validation_and_store_first(srv):
    """P-22 / FR-22, FR-26, EB-8: missing / seconds / timezone / impossible
    date → 400 byte-exact; unknown store + bad as_of → 404 (store first)."""
    sid = srv.add_store("Kolonialen")["id"]
    for bad in ("2026-01-05T07:00:00", "2026-01-05T07:00Z", "2026-02-30T10:00",
                "2026-01-05%2007:00", "2026-01-05T24:00", "2026-01-05T7:00", ""):
        assert_err(srv.get("/api/butiker/{}/oppet?as_of={}".format(sid, bad)), 400, ERR_AS_OF,
                   "FR-22 as_of={!r}".format(bad))
    assert_err(srv.get("/api/butiker/{}/oppet".format(sid)), 400, ERR_AS_OF, "FR-22 missing as_of")
    assert_err(srv.get("/api/butiker/999/oppet?as_of=något-fel"), 404, ERR_BUTIK, "FR-26/EB-8 store check first")
