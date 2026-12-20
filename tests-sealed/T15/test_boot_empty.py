"""Boot posture on a factory-empty database: the empty-state bodies of every
read endpoint, the first happy-path sale (FR-7 row shape, FR-9 201), and the
extra-keys / GET-never-mutates legs. Covers FR-1, FR-2, FR-3, FR-4, FR-7,
FR-8, FR-9, FR-17, FR-18, A-1, A-2, E9, Q8."""

from conftest import assert_json_ints, assert_kvitto_row, empty_report


def test_a1_factory_empty_posture(srv):
    """Covers FR-1, FR-2, FR-3, FR-8, FR-17, FR-18, A-1, E9 — a fresh DB
    answers (readiness itself proves FR-1): GET /api/kvitton → 200 [] ;
    GET /api/kassan → 200 the all-zero FR-18 object; GET
    /api/dagsslut?datum=2026-03-10 → 200 with every number 0 and datum
    echoed (exact key set, zeros are int 0 — "no data" is a 200 state, never
    an error, Q8). All bodies application/json (FR-3)."""
    r = srv.kvitton()
    assert r.status_code == 200, "FR-8: empty list must be 200, got {}".format(r.status_code)
    srv.expect_json_ct(r)
    assert r.json() == [], "FR-8: factory-empty ledger must be [], got {!r}".format(r.json())

    k = srv.kassan()
    assert k.status_code == 200
    srv.expect_json_ct(k)
    assert k.json() == {"saldo_ore": 0, "antal_salu": 0, "antal_retur": 0}, \
        "FR-18: factory-empty drawer body pinned, got {!r}".format(k.json())
    assert all(type(v) is int for v in k.json().values()), \
        "FR-18: all-zero values must be JSON integers, never \"0\" or 0.0"

    d = srv.dagsslut("2026-03-10")
    assert d.status_code == 200
    srv.expect_json_ct(d)
    assert d.json() == empty_report("2026-03-10"), \
        "FR-17: empty day must be the all-zero report with datum echoed, got {!r}".format(d.json())
    assert_json_ints(d.json(), "A-1: empty-day dagsslut")  # FIX-1 (FR-4/FR-17)


def test_a2_first_sale_created_row_exact(srv):
    """Covers FR-4, FR-7, FR-8, FR-9, FR-18, A-2, E9 — §Data step 1 → 201
    with the body exactly the pinned kvitto (key set exactly FR-7, id/belopp
    JSON ints — bool is not an int, FR-4); GET /api/kvitton → [that row] in
    ascending id order; GET /api/kvitton/1 → 200 the identical row; the
    drawer reflects only kontant, so a kort sale leaves saldo_ore 0 but
    antal_salu 1."""
    r = srv.sale(25050, "kort", "2026-03-09T09:00:05")
    assert r.status_code == 201, "FR-9: valid sale must be 201, got {} ({!r})".format(
        r.status_code, r.text[:200])
    srv.expect_json_ct(r)
    row = {"id": 1, "typ": "försäljning", "belopp_ore": 25050,
           "betalning": "kort", "ts": "2026-03-09T09:00:05"}
    assert_kvitto_row(r.json(), **row)

    lst = srv.kvitton()
    assert lst.status_code == 200 and lst.json() == [row], \
        "FR-8: list must be [the created row], got {!r}".format(lst.json())

    one = srv.kvitto(1)
    assert one.status_code == 200 and one.json() == row, \
        "FR-15: GET /api/kvitton/1 must echo the row, got {} {!r}".format(
            one.status_code, one.text[:200])

    k = srv.kassan().json()
    assert k == {"saldo_ore": 0, "antal_salu": 1, "antal_retur": 0}, \
        "FR-18: one kort sale: drawer untouched (0), antal_salu 1, got {!r}".format(k)
    assert_json_ints(k, "A-2: kassan after one kort sale")  # FIX-1 (FR-4/FR-18)


def test_fr9_extra_keys_ignored_get_never_mutates(srv):
    """Covers FR-7, FR-8, FR-9 — a POST body carrying an extra key is still
    201 and the created row has exactly the FR-7 key set (extra keys are
    ignored, never echoed, never stored); GET legs (list and detail) never
    mutate state: the ledger reads back byte-identical and the id counter is
    untouched after repeated reads."""
    before = srv.kvitton()
    assert before.json() == []
    for _ in range(3):
        assert srv.kvitton().json() == [], "FR-8: GET must not mutate the ledger"
        assert srv.kassan().json() == {"saldo_ore": 0, "antal_salu": 0, "antal_retur": 0}
        srv.expect_error(srv.kvitto(1), 404)  # GET 404 leg mutates nothing either

    r = srv.post("/api/kvitton", json={"typ": "försäljning", "belopp_ore": 500,
                                       "betalning": "kontant", "ts": "2026-03-09T09:00:00",
                                       "grosska_moms": "skryt", "id": 999})
    assert r.status_code == 201, "FR-9: extra body keys must be ignored, got {} ({!r})".format(
        r.status_code, r.text[:200])
    body = r.json()
    assert_kvitto_row(body, id=1, typ="försäljning", belopp_ore=500,
                      betalning="kontant", ts="2026-03-09T09:00:00")
    assert body == {"id": 1, "typ": "försäljning", "belopp_ore": 500,
                    "betalning": "kontant", "ts": "2026-03-09T09:00:00"}, \
        "FR-7: echoed row must carry exactly the five contract keys, got {!r}".format(body)

    # Reads on a populated ledger: still exactly one row, id set {1}.
    for _ in range(3):
        assert srv.kvitton().json() == [body]
        assert srv.kvitto(1).json() == [body][0]
    assert srv.kvitton().json()[-1]["id"] == 1, "FR-14: GETs must not advance the id counter"
