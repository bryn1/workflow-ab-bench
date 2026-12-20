"""FR-6 — GET /api/laddning/sessions + DELETE /api/laddning/sessions/{id}.

DELETE is 204 for ANY existing session whatever its dates — deletion is always
allowed because aggregation is read-time, "nothing is frozen" (FR-6 +
clarifications §Radering ar alltid tillaten); unknown id and a non-integer id
in the path answer 404 {"detail": "laddningssession finns inte"} (both pinned
by FR-6 — the non-integer path leg pins that FastAPI's default 422 array must
not answer here). There is no PUT (Non-goals).
"""
from conftest import MSG_SESSION_404


def test_fr6_delete_204_empty_body_then_404(lad):
    """Covers FR-6 / acceptance #9: DELETE of an existing session is 204 with
    NO body; the list drops it; a second DELETE answers 404 byte-exact
    {"detail": "laddningssession finns inte"}."""
    sc = lad.worked_scenario()
    s3 = sc["sessions"][2]

    resp = lad.session_delete(s3["id"])
    assert resp.status_code == 204, (resp.status_code, resp.text)
    assert resp.content == b"", resp.content  # 204: no body

    items = lad.sessions_get().json()["items"]
    assert [it["id"] for it in items] == [sc["sessions"][0]["id"],
                                          sc["sessions"][1]["id"]], items

    again = lad.session_delete(s3["id"])
    assert again.status_code == 404, (again.status_code, again.text)
    assert again.json() == {"detail": MSG_SESSION_404}, again.text


def test_fr6_delete_path_shape_and_any_date(lad):
    """Covers FR-6 (path handling + "whatever its dates"): a non-integer id in
    the path is the pinned 404 (NOT FastAPI's default validation-array 422 —
    FR-5's "FastAPI default never answers" posture extended to the path), a
    future-dated and a past-dated (2019) session are both deletable 204 — no
    bookkeeping freeze exists."""
    for bad_path in ("abc", "1.5", "0"):
        resp = lad.session_delete(bad_path)
        assert resp.status_code == 404, (bad_path, resp.status_code, resp.text)
        assert resp.json() == {"detail": MSG_SESSION_404}, (bad_path, resp.text)

    assert lad.stolpe_create("P1", None).status_code == 201
    future = lad.session_create(1, 1, "2030-01-01T10:00", "2030-01-01T12:00", "1.00")
    assert future.status_code == 201, future.text
    old = lad.session_create(1, 2, "2019-06-01T10:00", "2019-06-01T11:00", "2.00")
    assert old.status_code == 201, old.text

    for sid in (future.json()["id"], old.json()["id"]):
        resp = lad.session_delete(sid)
        assert resp.status_code == 204, (sid, resp.status_code, resp.text)
    assert lad.sessions_get().json() == {"items": []}


def test_fr6_delete_recomputes_statistics_read_time(lad):
    """Covers FR-6 + FR-7 acceptance #9 exactly: at price "3.75" the month
    totals 3 sessions / "14.00" / 52.5; DELETE the unit-2 session → 204 →
    statistik 2026-02 answers enheter with ONLY enhet 1 and totalt 2 sessions /
    "12.75" / 47.81 — the very next GET reflects the delete (no materialized
    aggregate anywhere)."""
    sc = lad.worked_scenario()
    assert lad.pris_post("3.75").status_code == 200
    resp = lad.statistik("2026-02")
    assert resp.json()["totalt"] == {"antal_sessioner": 3,
                                     "forbrukt_kwh": "14.00",
                                     "kostnad_kr": 52.5}, resp.text

    d = lad.session_delete(sc["sessions"][2]["id"])
    assert d.status_code == 204, d.text

    after = lad.statistik("2026-02").json()
    assert [e["enhet_id"] for e in after["enheter"]] == [1], after
    assert after["totalt"] == {"antal_sessioner": 2, "forbrukt_kwh": "12.75",
                               "kostnad_kr": 47.81}, after
