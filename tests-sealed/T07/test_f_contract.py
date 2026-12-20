"""T07 P-legs: wire contract — error bodies and determinism/persistence.

Cites: FR-3, FR-26, FR-28, EB-10.
"""

from conftest import assert_json_ct, json_of, snapshot


def test_p30_error_bodies_byte_exact(srv, seeded):
    """FR-26: every 400/404/409 body is exactly one single-key JSON object with the pinned Swedish string — same characters, same casing, no trailing punctuation."""
    r = srv.post("/api/elev", json={"name": ""})
    assert r.status_code == 400
    assert json_of(r) == {"error": "Ogiltig indata"}, \
        "FR-26: 400 body must be exactly {{'error': 'Ogiltig indata'}}, got {!r}".format(r.content)
    assert r.content.decode("utf-8").strip().endswith("}") , "FR-26: no trailing punctuation beyond the JSON object"

    r = srv.get("/api/elev/77/snitt")
    assert r.status_code == 404
    assert json_of(r) == {"error": "Hittades inte"}, "FR-26: 404 body: {!r}".format(r.content)

    r = srv.post("/api/elev", json={"name": "alice"})
    assert r.status_code == 409
    assert json_of(r) == {"error": "Finns redan"}, "FR-26: 409 body: {!r}".format(r.content)

    for r in (srv.post("/api/elev", json={"name": ""}), srv.get("/api/elev/77/snitt"),
              srv.post("/api/elev", json={"name": "BO"})):
        assert_json_ct(r)
        body = json_of(r)
        assert set(body) == {"error"}, "FR-26: error bodies carry exactly the one key: {!r}".format(body)


def test_p31_restart_persistence_and_replay(srv):
    """FR-28 + EB-10: byte-identical state across a process restart on the same SNITT_DB, and a replay of the same call sequence against a fresh DB reproduces byte-identical responses."""
    srv.run_seed_sequence()
    srv.run_worked_sequence()
    srv.put("/api/betyg/4", json={"grade": "B"})  # one update so rows carry mixed provenance
    srv.delete("/api/amne/6")                      # one cascade so Bild rows are gone
    srv.post("/api/betyg", json={"elev_id": 5, "amne_id": 3, "grade": "C"})  # a late row

    first = snapshot(srv)
    srv.restart(wipe_db=False)
    assert snapshot(srv) == first, "EB-10/FR-28: restart against the same SNITT_DB must leave every view byte-identical"

    srv.restart(wipe_db=True)  # identically seeded replay
    srv.run_seed_sequence()
    srv.run_worked_sequence()
    srv.put("/api/betyg/4", json={"grade": "B"})
    srv.delete("/api/amne/6")
    srv.post("/api/betyg", json={"elev_id": 5, "amne_id": 3, "grade": "C"})
    assert snapshot(srv) == first, \
        "FR-28: the same call sequence on a fresh DB must reproduce byte-identical responses (no wall clock, no randomness)"
