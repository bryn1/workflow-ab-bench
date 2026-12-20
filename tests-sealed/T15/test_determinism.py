"""FR-21 determinism (A-20): the service never reads a wall clock and uses no
randomness — replaying §Data steps 1–17 against two identically seeded (i.e.
equally empty) databases produces byte-identical statuses and bodies, step by
step, including the 4xx legs. Covers FR-6, FR-21, A-20, Q5."""

from conftest import WORKED_STEPS, NFD_MARKER


def _replay_capture(srv):
    """Run §Data steps 1–17, capturing (status, raw bytes) of every POST
    response plus the trailing read legs; also assert each step hits its
    pinned status so a wrong run cannot byte-match itself into a green."""
    trace = []
    for i, (label, payload, status, _err, _row) in enumerate(WORKED_STEPS[:17], start=1):
        r = srv.kvitta(payload)
        assert r.status_code == status, \
            "run step {} ({}): status {} != pinned {} (body {!r})".format(
                i, label, r.status_code, status, r.text[:120])
        trace.append((label, r.status_code, r.content))
    for name, r in (("list", srv.kvitton()),
                    ("kassan", srv.kassan()),
                    ("dagsslut-0310", srv.dagsslut("2026-03-10"))):
        trace.append((name, r.status_code, r.content))
    return trace


def test_a20_two_fresh_databases_replay_identically(srv):
    """Covers FR-21, A-20, Q5 — §Data steps 1–17 replayed against two fresh
    databases (run 1 on this test's factory-empty file; run 2 after a file
    wipe + restart, i.e. an equally-empty second database): every response
    status and every raw body byte-equal, step by step, 4xx legs included;
    neither run may carry a trace of wall-clock or randomness (a live clock
    value would differ between runs; no body carries the NFD marker)."""
    first = _replay_capture(srv)
    assert len(first) == 20  # 17 POST steps + 3 read legs — sanity on the trace shape

    srv.restart(wipe_db=True)  # identically seeded (equally empty) second database
    second = _replay_capture(srv)

    assert len(second) == len(first)
    for (n1, s1, b1), (n2, s2, b2) in zip(first, second):
        assert (n1, s1, b1) == (n2, s2, b2), \
            "FR-21: step {} replayed differently across fresh DBs: {!r} vs {!r}".format(
                n1, b1[:200], b2[:200])
    for _n, _s, b in first:
        assert NFD_MARKER not in b, "Q7: replay bodies must be NFC-only: {!r}".format(b[:200])
