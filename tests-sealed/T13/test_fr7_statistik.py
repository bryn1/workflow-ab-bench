"""FR-7 — GET /api/laddning/statistik?manad=YYYY-MM.

The month regex is the app's strict idiom mirrored BYTE-EXACT from app/r_tx.py
(`_MANAD_YM_RE`): ^\\d{4}-(0[1-9]|1[0-2])$ — a bare month number is NOT
accepted here (E6/clarifications §Manadsregex, contrast pinned against the
transactions filter, which keeps its bare 1–12 leniency). A session belongs
to the calendar month of its START (E4). enheter lists ONLY units that
charged (no roster padding), totals are exact sums of the shown per-session
numbers (FR-2), and every read reprices at the CURRENT pris (FR-2/clarify
§Pris: "the register prices everything at the CURRENT rate").
"""
from conftest import MSG_MANAD


def test_fr7_worked_month_byte_comparable(lad):
    """Covers FR-7 / acceptance #5 (byte-comparable): the Worked-example month
    answers the pinned JSON block EXACTLY — enheter [{"enhet_id":1,"beteckning":
    "1/1","antal_sessioner":2,"forbrukt_kwh":"12.75","kostnad_kr":31.88},
    {"enhet_id":2,"beteckning":"1/2","antal_sessioner":1,"forbrukt_kwh":"1.25",
    "kostnad_kr":3.12}] and totalt {"antal_sessioner":3,"forbrukt_kwh":"14.00",
    "kostnad_kr":35.0}. The half-even group values 3.12 and the total 35.0 are
    what a half-up implementation fails (3.13 → 35.01)."""
    lad.worked_scenario()
    resp = lad.statistik("2026-02")
    assert resp.status_code == 200, (resp.status_code, resp.text)
    assert resp.json() == {
        "manad": "2026-02",
        "pris_kr_per_kwh": "2.50",
        "enheter": [
            {"enhet_id": 1, "beteckning": "1/1", "antal_sessioner": 2,
             "forbrukt_kwh": "12.75", "kostnad_kr": 31.88},
            {"enhet_id": 2, "beteckning": "1/2", "antal_sessioner": 1,
             "forbrukt_kwh": "1.25", "kostnad_kr": 3.12},
        ],
        "totalt": {"antal_sessioner": 3, "forbrukt_kwh": "14.00",
                   "kostnad_kr": 35.0},
    }, resp.text


def test_fr7_manad_strict_regex_rejections(api, lad):
    """Covers FR-7 / acceptance #6 / E6: ONLY ^\\d{4}-(0[1-9]|1[0-2])$ passes;
    "2026-13", bare "6", "202602", "2026-06-01", "" and the missing key all
    answer 422 {"detail": "manad måste vara YYYY-MM"} — the byte-exact string
    the T03 contract idiom established. The missing-key leg proves `manad` is
    REQUIRED. E6's other direction: the EXISTING transactions filter KEEPS its
    bare 1–12 leniency (the deliberate contrast; T13 may not port it nor break
    the existing filter)."""
    for raw in ("2026-13", "6", "202602", "2026-06-01", "", "2026-0",
                "abcdefgh", "2026-00"):
        resp = api.get("/api/laddning/statistik", params={"manad": raw})
        assert resp.status_code == 422, (raw, resp.status_code, resp.text)
        assert resp.json() == {"detail": MSG_MANAD}, (raw, resp.text)

    missing = lad.statistik()  # no manad at all
    assert missing.status_code == 422, missing.text
    assert missing.json() == {"detail": MSG_MANAD}, missing.text

    # E6 contrast, spec wording only: "the existing transactions filter KEEPS
    # ACCEPTING BARE 1–12" (E6 / clarifications §Månadsregex / acceptance #6).
    # The YYYY-MM form on THIS filter is pinned nowhere in the corpus, so only
    # the bare-month legs are asserted here.
    for lenient in ("6", "12"):
        resp = api.get("/api/transactions", params={"manad": lenient})
        assert resp.status_code == 200, (lenient, resp.status_code, resp.text)


def test_fr7_empty_month_is_zeros_never_error(api, lad):
    """Covers FR-7 / acceptance #7 / clarify §Tom manad: a valid YYYY-MM with
    zero sessions (the worked month has only 2026-02 rows) is a 200 STATE:
    enheter [], totalt zeros with "forbrukt_kwh": "0.00" and kostnad_kr 0.0 —
    an empty month must not be an error, and the echo carries manad + pris."""
    resp = lad.statistik("2026-03")
    assert resp.status_code == 200, (resp.status_code, resp.text)
    assert resp.json() == {
        "manad": "2026-03",
        "pris_kr_per_kwh": "2.50",
        "enheter": [],
        "totalt": {"antal_sessioner": 0, "forbrukt_kwh": "0.00",
                   "kostnad_kr": 0.0},
    }, resp.text


def test_fr7_midnight_crossing_session_counts_in_start_month(lad):
    """Covers FR-7 / E4 / clarify §Vilken manad: a session
    2026-01-31T22:00 → 2026-02-01T06:00 counts in 2026-01 ONLY — January
    statistik includes it (enhet row + totalt), February statistik does not
    see it at all (start-month attribution, no proration)."""
    assert lad.stolpe_create("P1", None).status_code == 201
    s = lad.session_create(1, 1, "2026-01-31T22:00", "2026-02-01T06:00", "2.00")
    assert s.status_code == 201, s.text

    jan = lad.statistik("2026-01").json()
    assert jan["enheter"] == [{"enhet_id": 1, "beteckning": "1/1",
                               "antal_sessioner": 1, "forbrukt_kwh": "2.00",
                               "kostnad_kr": 5.0}], jan
    assert jan["totalt"] == {"antal_sessioner": 1, "forbrukt_kwh": "2.00",
                             "kostnad_kr": 5.0}, jan

    feb = lad.statistik("2026-02").json()
    assert feb["enheter"] == [], feb
    assert feb["totalt"] == {"antal_sessioner": 0, "forbrukt_kwh": "0.00",
                             "kostnad_kr": 0.0}, feb


def test_fr7_enheter_excludes_idle_units_sorted_and_totals_exact(lad):
    """Covers FR-7 enheter rules: exactly the units with >= 1 session in the
    month, sorted by enhet_id ascending — the 36-unit roster is NOT padded
    (contrast the T03 reconciliation view); the totals row is the exact sum of
    the SHOWN rows (FR-2: totals are sums of the already-rounded per-session
    numbers, one outer noise-strip round)."""
    sc = lad.worked_scenario()
    data = lad.statistik("2026-02").json()
    assert len(data["enheter"]) == 2, data  # 34 idle units excluded
    assert [e["enhet_id"] for e in data["enheter"]] == [1, 2], data
    shown_sum = round(sum(e["kostnad_kr"] for e in data["enheter"]), 2)
    assert shown_sum == data["totalt"]["kostnad_kr"], data
    kwh_sum = "%.2f" % sum(float(e["forbrukt_kwh"]) for e in data["enheter"])
    assert kwh_sum == data["totalt"]["forbrukt_kwh"], data


def test_fr7_read_time_reprice_reflects_immediately(lad):
    """Covers FR-2 / FR-3 / acceptance #8 / E7: after POST pris "3.75" the very
    next reads show beraknad_kostnad 2.81 / 45.0 / 4.69 (sessions) and statistik
    47.81 / 4.69 / 52.5 — while the STORED forbrugt_kwh strings stay
    byte-identical; DELETE + re-POST is priced at the new rate (read-time
    pricing, stored rows never rewritten)."""
    sc = lad.worked_scenario()
    stored_before = lad.sessions_get().text

    assert lad.pris_post("3.75").status_code == 200
    sessions = lad.sessions_get().json()["items"]
    assert [s["beraknad_kostnad"] for s in sessions] == [2.81, 45.0, 4.69], sessions
    assert [s["forbrugt_kwh"] for s in sessions] == ["0.75", "12.00", "1.25"], sessions

    st = lad.statistik("2026-02").json()
    assert st["pris_kr_per_kwh"] == "3.75", st
    assert [e["kostnad_kr"] for e in st["enheter"]] == [47.81, 4.69], st
    assert st["totalt"]["kostnad_kr"] == 52.5, st

    # E7: delete + re-post prices the fresh row at the CURRENT rate
    s3 = sc["sessions"][2]
    assert lad.session_delete(s3["id"]).status_code == 204
    repost = lad.session_create(2, 2, "2026-02-03T08:15", "2026-02-03T16:45", "1.25")
    assert repost.status_code == 201, repost.text
    assert repost.json()["beraknad_kostnad"] == 4.69, repost.json()
    # stored kWh spellings are byte-identical to before the re-price
    import json as _json
    rows = [(r["id"], r["forbrugt_kwh"]) for r in
            _json.loads(stored_before)["items"]]
    now = {r["id"]: r["forbrugt_kwh"] for r in lad.sessions_get().json()["items"]}
    for sid, kwh in rows[:2]:  # S1/S2 untouched; S3 deleted+recreated
        assert now.get(sid) == kwh, (sid, now)
