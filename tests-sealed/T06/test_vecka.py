"""/vecka: ISO-week validation, merge math, worked examples A and B.

Rows: P-17, P-23, P-24, P-25; EB-6, EB-7; FR-19, FR-23, FR-24.
Expected bodies are hand-checked against spec §Worked example A/B tables.
"""

from conftest import ERR_BUTIK, ERR_VECKA, assert_err


def _iv(fran, till):
    return {"fran": fran, "till": till}


def _dag(datum, veckodag, intervall, undantag):
    return {"datum": datum, "veckodag": veckodag, "intervall": intervall, "undantag": undantag}


def _vecka(srv, sid, w):
    r = srv.get("/api/butiker/{}/vecka?vecka={}".format(sid, w))
    assert r.status_code == 200, "vecka={}: expected 200, got {} {!r}".format(w, r.status_code, r.text[:200])
    return r.json()


def test_week_validation_real_iso_weeks_only(srv):
    """P-23 / FR-23, EB-7: 2026-W53 valid (2026 has 53 weeks), 2025-W53 phantom
    → 400; bad shapes (W00, missing W, lowercase w) → 400; far-future week 200."""
    sid = srv.add_store("Kolonialen")["id"]
    assert _vecka(srv, sid, "2026-W53")["vecka"] == "2026-W53", "EB-7 2026-W53 is real"
    assert _vecka(srv, sid, "2031-W01")["vecka"] == "2031-W01", "FR-23 future week not an error"
    for bad in ("2025-W53", "2026-W00", "2026-W54", "2026-07", "2026-w01", "2026-W1", "2025-W52-1", ""):
        assert_err(srv.get("/api/butiker/{}/vecka?vecka={}".format(sid, bad)), 400, ERR_VECKA,
                   "FR-23 vecka={!r}".format(bad))
    assert_err(srv.get("/api/butiker/{}/vecka".format(sid)), 400, ERR_VECKA, "FR-23 missing vecka")
    assert_err(srv.get("/api/butiker/999/vecka?vecka=2026-W02"), 404, ERR_BUTIK, "FR-26 store check first")


def test_vecka_w02_full_body(seeded):
    """P-24 / FR-24 (+FR-19/FR-20): full 200 body equals Worked example A —
    7 Mon–Sun days, merged intervall, undantag objects, day order ascending."""
    srv, sid, _ = seeded
    body = _vecka(srv, sid, "2026-W02")
    assert body == {
        "butik_id": sid,
        "vecka": "2026-W02",
        "dagar": [
            _dag("2026-01-05", "måndag", [_iv("07:00", "18:00")], None),
            _dag("2026-01-06", "tisdag", [], {"id": 1, "datum": "2026-01-06", "typ": "stängd",
                                              "fran": None, "till": None}),
            _dag("2026-01-07", "onsdag", [_iv("09:00", "17:00")], None),
            _dag("2026-01-08", "torsdag", [_iv("09:00", "17:00")], None),
            _dag("2026-01-09", "fredag", [_iv("09:00", "21:00")],
                 {"id": 2, "datum": "2026-01-09", "typ": "öppen", "fran": "17:00", "till": "21:00"}),
            _dag("2026-01-10", "lördag", [_iv("10:00", "14:00")], None),
            _dag("2026-01-11", "söndag", [_iv("08:00", "13:00")],
                 {"id": 3, "datum": "2026-01-11", "typ": "öppen", "fran": "08:00", "till": "13:00"}),
        ],
    }, "P-24 worked example A byte-for-byte (dict-compare = value-exact)"


def test_vecka_w01_cross_year_full_body(seeded):
    """P-25 / FR-23, FR-24, EB-6: ISO 2026-W01 lists calendar days
    2025-12-29 … 2026-01-04; 2025-12-31 stängd → []; 2026-01-03 whole-day öppen
    merged over lördag template → [{00:00,24:00}]; first/last day exact."""
    srv, sid, _ = seeded
    body = _vecka(srv, sid, "2026-W01")
    assert body == {
        "butik_id": sid,
        "vecka": "2026-W01",
        "dagar": [
            _dag("2025-12-29", "måndag", [_iv("07:00", "18:00")], None),
            _dag("2025-12-30", "tisdag", [_iv("09:00", "17:00")], None),
            _dag("2025-12-31", "onsdag", [], {"id": 4, "datum": "2025-12-31", "typ": "stängd",
                                              "fran": None, "till": None}),
            _dag("2026-01-01", "torsdag", [_iv("09:00", "17:00")], None),
            _dag("2026-01-02", "fredag", [_iv("09:00", "17:00")], None),
            _dag("2026-01-03", "lördag", [_iv("00:00", "24:00")],
                 {"id": 5, "datum": "2026-01-03", "typ": "öppen", "fran": "00:00", "till": "24:00"}),
            _dag("2026-01-04", "söndag", [], None),
        ],
    }, "P-25/EB-6 worked example B (cross-year week, prior-year dates first-class)"


def test_merge_math_on_week_days(seeded):
    """P-17 / FR-12, FR-19, FR-24: merge visible only in the week view —
    overlapping 07:00–12:00+11:30–18:00 → one 07:00–18:00; touching
    template 09:00–17:00 + öppen 17:00–21:00 → one 09:00–21:00."""
    srv, sid, _ = seeded
    dagar = {d["datum"]: d for d in _vecka(srv, sid, "2026-W02")["dagar"]}
    assert dagar["2026-01-05"]["intervall"] == [_iv("07:00", "18:00")], "FR-19 overlapping merge"
    assert dagar["2026-01-09"]["intervall"] == [_iv("09:00", "21:00")], "FR-19 touching merge with exception"
    # multi-interval day keeps disjoint intervals separate and ascending
    srv.put_weekday(sid, "söndag", [_iv("08:00", "10:00"), _iv("13:00", "15:00")])
    dag = {d["datum"]: d for d in _vecka(srv, sid, "2026-W03")["dagar"]}["2026-01-18"]
    assert dag["intervall"] == [_iv("08:00", "10:00"), _iv("13:00", "15:00")], "FR-19 no false merge"
