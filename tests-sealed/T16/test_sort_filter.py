"""GET /api/lån ordering and the exact status filter (A-11), including the
empty states. Covers FR-15, FR-20, A-11."""

from conftest import ERR_STATUS


def test_a11_sort_order_and_status_filter(srv):
    """Covers FR-15, FR-20, A-11 — self-contained order row: POST
    /api/seed/reset (which answers the byte-exact {"ok": true}); create bok
    1 (exemplar 3) + medlemmar 1,2,3; lån 1 (m1, 2028-01-01), lån 2 (m2,
    2027-12-28), lån 3 (m3, 2028-01-01); GET /api/lån orders by
    (utlånad_datum, id) → ids [2, 1, 3]; after returning lån 2,
    ?status=aktiv → ids [1, 3] and ?status=avslutad → ids [2]; a wrong
    filter value answers 400 {"error": "ogiltigt status"} byte-exactly
    ("akt", and the upper-case "AKTIV" — the values are byte-exact lower-
    case)."""
    r = srv.reset()
    assert r.status_code == 200 and r.content == b'{"ok": true}', \
        "FR-20: reset body {!r}".format(r.content)

    srv.add_bok("Trea", "s16", 3)
    for namn in ("Anna", "Bertil", "Cesar"):
        srv.add_medlem(namn)
    srv.make_lan(1, 1, "2028-01-01")   # lån 1
    srv.make_lan(1, 2, "2027-12-28")   # lån 2 (earliest date)
    srv.make_lan(1, 3, "2028-01-01")   # lån 3 (same date as lån 1, higher id)

    rows = srv.lan_list_json()
    assert [x["id"] for x in rows] == [2, 1, 3], \
        "FR-15/A-11: order must be (utlånad_datum, id) ascending, got {!r}".format(
            [x["id"] for x in rows])

    assert srv.returnera(2, "2028-01-05").status_code == 200
    assert [x["id"] for x in srv.lan_list_json("aktiv")] == [1, 3], "A-11: ?status=aktiv"
    assert [x["id"] for x in srv.lan_list_json("avslutad")] == [2], "A-11: ?status=avslutad"

    for wrong in ("akt", "AKTIV", "Aktiv", "avslutad ", "ledig"):
        r = srv.get("/api/lån", params={"status": wrong})
        srv.expect_bytes(r, 400, ERR_STATUS)
        assert r.content == b'{"error": "ogiltigt status"}', \
            "FR-15: filter-error body {!r} != byte-exact".format(r.content)


def test_status_filter_empty_states(srv):
    """Covers FR-15, E5 — on the factory-empty service the filters answer
    the byte-exact empty list for both statuses and the unfiltered list; a
    wrong status value is a 400 even while nothing exists (the check is
    shape-level, not state-level)."""
    assert srv.get("/api/lån").content == b"[]", "FR-15: unfiltered empty list"
    for status in ("aktiv", "avslutad"):
        r = srv.get("/api/lån", params={"status": status})
        assert r.status_code == 200 and r.content == b"[]", \
            "E5: ?status={} on empty DB got {} {!r}".format(status, r.status_code, r.content[:120])
    srv.expect_bytes(srv.get("/api/lån", params={"status": "förfallen"}), 400, ERR_STATUS)
