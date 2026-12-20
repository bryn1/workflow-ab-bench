"""Restart persistence and id monotonicity (A-15), the FR-19 replay
determinism leg, and POST /api/seed/reset: byte-exact body, factory-empty
aftermath indistinguishable from a fresh DB file, and refused writes
consuming no id. Covers FR-20, FR-19, FR-1, A-15, A-16, E8, Q2."""

from conftest import ERR_BOK_404, ERR_CAP, ERR_DATUM, ERR_ID, ERR_UNDERLAG


def test_a15_restart_persistence_and_id_sequence(srv):
    """Covers FR-20, FR-1, A-15 — create böcker 1,2,3, DELETE bok 2, stop
    the server and start a SECOND process against the same BIBLIOTET_DB:
    GET /api/böcker reads back byte-identical [bok 1, bok 3] and GET
    /api/lån byte-identical; the next POST /api/böcker gets id 4 — never 1,
    never the deleted 2 (ids are COALESCE(MAX(id),0)+1 at INSERT; a restart
    never renumbers and never restarts the sequence while any row remains,
    and the deleted id is not reused while a higher id exists)."""
    for titel in ("Ett", "Två", "Tre"):
        srv.add_bok(titel, "k-" + titel, 2)
    d = srv.delete("/api/böcker/2")
    assert d.status_code == 204
    srv.add_medlem("Maja")
    srv.make_lan(1, 1, "2028-01-01")
    srv.make_lan(3, 1, "2028-01-02")

    before = srv.get("/api/böcker")
    before_lan = srv.get("/api/lån")

    srv.restart()                               # same DB file, SECOND server

    after = srv.get("/api/böcker")
    assert (after.status_code, after.content) == (before.status_code, before.content), \
        "A-15: bok list not byte-identical after restart: {!r} vs {!r}".format(
            before.content[:200], after.content[:200])
    assert [b["id"] for b in after.json()] == [1, 3], \
        "A-15: restart must read back [bok 1, bok 3], got {!r}".format(after.json())
    after_lan = srv.get("/api/lån")
    assert (after_lan.status_code, after_lan.content) == (before_lan.status_code, before_lan.content), \
        "A-15: lån list not byte-identical after restart"

    r = srv.post("/api/böcker", json={"titel": "Nästa", "isbn": "n", "exemplar": 1})
    assert r.status_code == 201 and r.json()["id"] == 4, \
        "A-15/FR-20: after rows {1,3} the next id is 4 — never 1, never the deleted 2, got {!r}".format(
            r.text[:160])
    lan3 = srv.make_lan(1, 1, "2028-01-03")
    assert lan3["id"] == 3, \
        "FR-20: lån ids continue COALESCE(MAX(id),0)+1 across the restart, got {!r}".format(lan3)


def test_fr19_replay_is_byte_identical(srv):
    """Covers FR-19 — the SAME scripted call sequence (creates, a date-400,
    an id-400, a 404, a cap-409, a return and the fee query) executed twice
    against two identically-seeded (wiped) databases produces byte-identical
    results: status codes AND raw response bytes, step by step. No wall
    clock and no randomness may leak into any body; the 4xx legs must
    survive the replay too (sanity-checked before the comparison — a replay
    that silently loses a refusal is caught there)."""
    def sequence(s):
        return [
            ("bok", s.post("/api/böcker", json={"titel": "T", "isbn": "i", "exemplar": 1})),
            ("medlem-a", s.post("/api/medlemmar", json={"namn": "A"})),
            ("medlem-b", s.post("/api/medlemmar", json={"namn": "B"})),
            ("medlem-c", s.post("/api/medlemmar", json={"namn": "C"})),
            ("medlem-d", s.post("/api/medlemmar", json={"namn": "D"})),
            ("bok-2", s.post("/api/böcker", json={"titel": "T2", "isbn": "i2", "exemplar": 3})),
            ("datum-400", s.post("/api/lån", json={"bok_id": 2, "medlem_id": 1,
                                                   "utlånad_datum": "2026-02-29"})),
            ("id-400", s.get("/api/böcker/xyz")),
            ("bok-404", s.post("/api/lån", json={"bok_id": 9, "medlem_id": 1,
                                                 "utlånad_datum": "2028-01-01"})),
            ("lån-1", s.post("/api/lån", json={"bok_id": 2, "medlem_id": 1,
                                               "utlånad_datum": "2028-01-01"})),
            ("lån-2", s.post("/api/lån", json={"bok_id": 2, "medlem_id": 1,
                                               "utlånad_datum": "2028-01-02"})),
            ("lån-3", s.post("/api/lån", json={"bok_id": 2, "medlem_id": 1,
                                               "utlånad_datum": "2028-01-03"})),
            ("cap-409", s.post("/api/lån", json={"bok_id": 2, "medlem_id": 1,
                                                 "utlånad_datum": "2028-01-04"})),
            ("lån-4", s.post("/api/lån", json={"bok_id": 1, "medlem_id": 2,
                                               "utlånad_datum": "2027-12-01"})),
            ("return", s.post("/api/lån/2/returnera", json={"återlämnad_datum": "2028-02-01"})),
            ("fee", s.get("/api/försening?as_of=2028-03-01")),
            ("lists", s.get("/api/lån")),
        ]

    first = [(name, resp.status_code, resp.content) for name, resp in sequence(srv)]
    by_name = {name: code for name, code, _ in first}
    assert by_name["bok"] == 201 and by_name["lån-1"] == 201 and by_name["return"] == 200
    assert by_name["datum-400"] == 400 and by_name["id-400"] == 400, \
        "FR-19: replay sequence lost its shape-400 legs"
    assert by_name["bok-404"] == 404 and by_name["cap-409"] == 409, \
        "FR-19: replay sequence lost its 404/409 legs"

    srv.restart(wipe_db=True)                    # identically seeded by replay
    second = [(name, resp.status_code, resp.content) for name, resp in sequence(srv)]
    assert len(second) == len(first)
    for (n1, c1, b1), (n2, c2, b2) in zip(first, second):
        assert (n1, c1, b1) == (n2, c2, b2), \
            "FR-19: step {} replayed differently: {} {!r} vs {} {!r}".format(n1, c1, b1[:160], c2, b2[:160])


def test_fr20_reset_exact_and_indistinguishable(srv):
    """Covers FR-20, E8, Q2, A-16 — after writes POST /api/seed/reset
    answers 200 with the byte-exact body {"ok": true} and empties böcker,
    medlemmar and lån (every list byte-exact b"[]"); afterwards a new bok
    gets id 1 again (ids restart ONLY because of the explicit factory
    reset, never after a plain restart — A-15 owns that leg). The post-reset
    service is INDISTINGUISHABLE from a fresh DB file: the three lists and
    the same fresh POST answer identical bytes either way (reset and fresh
    file are ONE state, Q2)."""
    srv.add_bok("Ett", "a", 1)
    srv.add_bok("Två", "b", 1)
    srv.add_medlem("Tora")
    srv.make_lan(1, 1, "2028-01-01")

    r = srv.reset()
    assert r.status_code == 200, "FR-20: reset got {}".format(r.status_code)
    srv.expect_json_ct(r)
    assert r.content == b'{"ok": true}', \
        'FR-20: reset body {!r} != byte-exact {{"ok": true}}'.format(r.content)

    reset_capture = [srv.get("/api/böcker").content,
                     srv.get("/api/medlemmar").content,
                     srv.get("/api/lån").content]
    assert reset_capture == [b"[]", b"[]", b"[]"], \
        'FR-20: after reset every list must read b"[]": {!r}'.format(reset_capture)

    fresh_bok = srv.post("/api/böcker", json={"titel": "Noll", "isbn": "z", "exemplar": 2})
    assert fresh_bok.status_code == 201 and fresh_bok.json()["id"] == 1, \
        "E8: after the explicit reset the next bok id is 1 again, got {!r}".format(fresh_bok.text[:120])
    reset_bok_bytes = fresh_bok.content

    # Indistinguishability: the same POSTs on a wiped-file boot answer the
    # same bytes and the same ids (a reset and a fresh DB are ONE state, Q2).
    srv.restart(wipe_db=True)
    fresh_capture = [srv.get("/api/böcker").content,
                     srv.get("/api/medlemmar").content,
                     srv.get("/api/lån").content]
    assert fresh_capture == reset_capture == [b"[]", b"[]", b"[]"], \
        "Q2: reset aftermath differs from a fresh DB file"
    fresh_bok = srv.post("/api/böcker", json={"titel": "Noll", "isbn": "z", "exemplar": 2})
    assert fresh_bok.content == reset_bok_bytes, \
        "Q2/E8: fresh boot {!r} != post-reset {!r}".format(fresh_bok.content, reset_bok_bytes)


def test_refused_writes_consume_no_id(srv):
    """Covers FR-20 (id monotonicity), FR-4, FR-13(4) — refused writes
    consume NO id: a shape-400, an existence-404 and a manual id-400 on
    both POST routes leave the sequences untouched, so the next bok is id 2
    and the next lån id continues strictly. When the cap 409 joins the
    party (medlem 1 with three aktive lån refused on its fourth), nothing
    is created and GET /api/lån is unchanged; the next member's loan then
    takes the exact next id — a gap-free sequence proves the refusal
    consumed nothing."""
    srv.add_bok("Första", "a", 3)
    srv.add_medlem("Maja")

    srv.expect_bytes(srv.post("/api/böcker", json={"titel": "x"}), 400, ERR_UNDERLAG)
    srv.expect_bytes(srv.post("/api/medlemmar", json={}), 400, ERR_UNDERLAG)
    srv.expect_bytes(srv.lan(99, 1, "2028-01-01"), 404, ERR_BOK_404)
    srv.expect_bytes(srv.get("/api/böcker/abc"), 400, ERR_ID)

    bok2 = srv.add_bok("Andra", "b", 3)
    assert bok2["id"] == 2, "FR-20: refused POSTs consumed a bok id, got {!r}".format(bok2)

    lan1 = srv.make_lan(1, 1, "2028-01-01")
    assert lan1["id"] == 1
    srv.expect_bytes(srv.lan(1, 1, "2026-02-29"), 400, ERR_DATUM)
    srv.expect_bytes(srv.lan(77, 1, "2028-01-02"), 404, ERR_BOK_404)
    lan2 = srv.make_lan(1, 1, "2028-01-02")
    assert lan2["id"] == 2, "FR-20: refused lån POSTs consumed a lån id"

    # Cap leg: Maja takes a third active loan, then the fourth is refused.
    srv.add_bok("Tredje", "c", 1)               # bok 3
    srv.make_lan(3, 1, "2028-01-03")            # lån 3 — Maja at tre aktiva
    before = srv.get("/api/lån").content
    srv.expect_bytes(srv.lan(1, 1, "2028-01-04"), 409, ERR_CAP)
    assert srv.get("/api/lån").content == before, \
        "FR-13(4): the cap refusal changed GET /api/lån"

    srv.add_medlem("Olof")
    lan4 = srv.make_lan(1, 2, "2028-01-06")     # fresh member: exact next id
    assert lan4["id"] == 4, \
        "FR-20: the cap refusal consumed a lån id — next id is {}, expected 4 (gap-free)".format(lan4["id"])
