"""GET /api/kassan — the all-time cash-drawer balance (kontant sales minus
kontant refunds, other payment types irrelevant to the drawer) and the
all-time row counts. Covers FR-12, FR-18, A-7, A-1, Q4, Q8."""

from conftest import assert_json_ints, replay

KASSAN_KEYS = {"saldo_ore", "antal_salu", "antal_retur"}


def test_a7_kassan_after_worked_example(srv):
    """Covers FR-12, FR-18, A-7, Q4 — after §Data step 22 the drawer is
    exactly {"saldo_ore": 10001, "antal_salu": 7, "antal_retur": 4}: kontant
    sales 10000+4575+1+500 = 15076 minus kontant refunds 4575+500 = 5075
    = 10001 (equals the day-nets 10000+1+0); the kort/swish rows never move
    the drawer; counts are all-time (7 sales, 4 refunds of the 11 rows).
    Exact key set, int values, and never negative (FR-12 invariant, Q8)."""
    replay(srv, through=22)
    r = srv.kassan()
    assert r.status_code == 200
    srv.expect_json_ct(r)
    body = r.json()
    assert set(body) == KASSAN_KEYS, "FR-18: kassan key set pinned, got {!r}".format(body)
    assert body == {"saldo_ore": 10001, "antal_salu": 7, "antal_retur": 4}, \
        "FR-18/A-7: kassan after step 22 pinned, got {!r}".format(body)
    assert type(body["saldo_ore"]) is int and body["saldo_ore"] >= 0, \
        "FR-18: saldo_ore must be a non-negative JSON int (a negative drawer is a bug)"
    assert_json_ints(body, "A-7: kassan after step 22")  # FIX-1: counts too, not just saldo


def test_kassan_ladder_kontant_only(srv):
    """Covers FR-18, Q4 — the drawer tracks kontant legs only: sale kontant
    5000 → {5000,1,0}; retur kontant 2000 → {3000,1,1}; sale kort 1000 →
    drawer unchanged, counts 2/1; sale swish 700 → unchanged, 3/1; retur
    kontant 3000 (== net, legal) → {0,3,2} — the drawer may reach exactly 0
    (Q4: no opening float) but the refused overshoot leg (retur kontant 1 on
    net 0) keeps it pinned at 0, never negative."""
    # Every drawer read on the ladder is pinned by value AND by JSON-int
    # type (FIX-1, FR-4/FR-18: equality alone hides a float-typed drawer —
    # {"saldo_ore": 3000.0} == {"saldo_ore": 3000} is True).
    def drawer(where):
        body = srv.kassan().json()
        assert_json_ints(body, "kassan ladder: " + where)  # FIX-1 (FR-4/FR-18)
        return body

    srv.sale(5000, "kontant", "2026-04-01T09:00:00")
    assert drawer("after sale kontant 5000") == {"saldo_ore": 5000, "antal_salu": 1, "antal_retur": 0}
    srv.sale(2000, "kontant", "2026-04-01T09:01:00", typ="retur")
    assert drawer("after retur kontant 2000") == {"saldo_ore": 3000, "antal_salu": 1, "antal_retur": 1}
    srv.sale(1000, "kort", "2026-04-01T09:02:00")
    assert drawer("after sale kort 1000") == {"saldo_ore": 3000, "antal_salu": 2, "antal_retur": 1}
    srv.sale(700, "swish", "2026-04-01T09:03:00")
    assert drawer("after sale swish 700") == {"saldo_ore": 3000, "antal_salu": 3, "antal_retur": 1}

    r = srv.sale(3001, "kontant", "2026-04-01T09:04:00", typ="retur")
    srv.expect_error(r, 409)  # 3001 > net 3000 — drawer may NOT go negative
    assert drawer("after refused retur 3001") == {"saldo_ore": 3000, "antal_salu": 3, "antal_retur": 1}, \
        "FR-12: a refused retur changes neither the ledger nor the drawer"

    srv.sale(3000, "kontant", "2026-04-01T09:05:00", typ="retur")
    assert drawer("after retur 3000 == net") == {"saldo_ore": 0, "antal_salu": 3, "antal_retur": 2}, \
        "FR-18: drawer exactly zero after full kontant refund (Q4, no float)"
