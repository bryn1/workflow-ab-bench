"""Clock-free replay determinism and SQLite persistence/reset.

Rows: P-27, P-28; FR-27, FR-28; EB-10; Q7, Q12.
"""

import json


def _recordings(srv):
    """A fixed read sequence over the seeded state: status + raw bytes,
    including error paths (400/404 bodies must replay too)."""
    seq = [
        "/api/butiker",
        "/api/butiker/1",
        "/api/butiker/1/oppettider",
        "/api/butiker/1/undantag",
        "/api/butiker/1/vecka?vecka=2026-W01",
        "/api/butiker/1/vecka?vecka=2026-W02",
        "/api/butiker/1/vecka?vecka=2025-W53",
        "/api/butiker/1/oppet?as_of=2026-01-05T07:00",
        "/api/butiker/1/oppet?as_of=2026-01-05T18:00",
        "/api/butiker/1/oppet?as_of=2026-01-09T17:15",
        "/api/butiker/1/oppet?as_of=2026-02-30T10:00",
        "/api/butiker/999/oppet?as_of=2026-01-05T07:00",
        "/api/hittas-inte",
    ]
    return [(r.status_code, r.content) for r in (srv.get(p) for p in seq)]


def test_replay_on_identically_seeded_db_is_byte_identical(srv):
    """P-27 / FR-27, Q7: replay the seed + read sequence against a freshly
    wiped, identically seeded DB — every response byte-identical, no
    request-time value anywhere (a clock read would change at least one)."""
    srv.seed_spec()
    first = _recordings(srv)
    again_same_run = _recordings(srv)
    assert [(s, b) for s, b in again_same_run] == first, "FR-27 same-DB repeat must be byte-identical"
    srv.restart(wipe_db=True)                    # fresh DB file, identical seed
    srv.seed_spec()
    second = _recordings(srv)
    for (s1, b1), (s2, b2) in zip(first, second):
        assert s1 == s2, "FR-27 status differs on replay: {} vs {}".format(s1, s2)
        assert b1 == b2, "FR-27 replay bytes differ: {!r} vs {!r}".format(b1[:120], b2[:120])
    assert len(first) == len(second) == 13
    # sanity: the recorded bodies are real answers, not an empty-equals-empty pass
    assert json.loads(first[0][1]) == [{"id": 1, "namn": "Kolonialen"}]
    assert json.loads(first[7][1])["oppet"] is True


def test_persistence_across_restart_and_factory_reset(seeded):
    """P-28 / FR-28, Q12, EB-10: stop + start on the same ÖPPETRIDR_DB file →
    stores, templates and exceptions read back byte-identical; stop + delete
    file + start → factory-empty ([] and 404s)."""
    srv, sid, _ = seeded
    before = _recordings(srv)
    srv.restart(wipe_db=False)                   # same SQLite file (FR-28)
    after = _recordings(srv)
    assert before == after, "FR-28 state must survive restart byte-identically"
    # a write after restart still works on the reloaded DB (durability, not cache)
    assert srv.post("/api/butiker", json={"namn": "Vaken Kiosk"}).status_code == 201
    assert srv.get("/api/butiker/2").json() == {"id": 2, "namn": "Vaken Kiosk"}
    srv.restart(wipe_db=True)                    # file deleted → factory-empty (EB-10)
    assert srv.get("/api/butiker").json() == [], "FR-28 factory-empty after DB delete"
    from conftest import ERR_BUTIK, assert_err
    assert_err(srv.get("/api/butiker/1"), 404, ERR_BUTIK, "FR-28 dead ids 404 after reset")
    assert_err(srv.get("/api/butiker/1/oppettider"), 404, ERR_BUTIK, "FR-28 template gone after reset")
    assert_err(srv.get("/api/butiker/1/undantag"), 404, ERR_BUTIK, "FR-28 exceptions gone after reset")
