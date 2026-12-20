"""FR-4 / FR-6 — joining and reading the kö: row shape, guards, total order.

Covers acceptance legs 3–4 + E1/E6/E8. The queue order is the spec's total
order: yta asc, then (anmald_datum, id) asc — "this total order IS the queue
order" (FR-6).
"""
from conftest import assert_detail, items_of


def test_join_happy_exact_row(park, unit_id):
    """Covers FR-4/FR-6 + acceptance leg 3: 201 returns the exact FR-6 row
    (status "ko", plats_id null) with beteckning live-joined from the unit."""
    uid = unit_id("2/1")
    r = park.join(uid, "bil", "2026-01-05")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body == {"id": body["id"], "unit_id": uid, "beteckning": "2/1",
                    "yta": "bil", "anmald_datum": "2026-01-05",
                    "status": "ko", "plats_id": None}, body

    items = items_of(park.ko())
    assert len(items) == 1 and items[0] == body, (items, body)


def test_join_unknown_unit_404(park):
    """Covers FR-4 + acceptance leg 3: unknown unit_id -> 404 with the spec's
    byte-identical wording."""
    assert_detail(park.join(999999, "bil", "2026-01-05"), 404,
                  "enheten finns inte")
    assert items_of(park.ko()) == []


def test_join_malformed_input_422(park, unit_id):
    """Covers FR-4 + acceptance leg 3 + E8: a not-real ISO date and an unknown
    yta answer 422 with the pinned Swedish strings; nothing is created."""
    datum = "anmald_datum måste vara ett giltigt ISO-datum (YYYY-MM-DD)"
    uid = unit_id("2/1")
    assert_detail(park.join(uid, "bil", "2026-13-45"), 422, datum)
    assert_detail(park.join(uid, "bil", "20260105"), 422, datum)
    assert_detail(park.join(uid, "bil", "2026-01-05T00:00"), 422, datum)
    assert_detail(park.join(uid, "båt", "2026-01-05"), 422,
                  "yta måste vara bil eller mc")
    assert items_of(park.ko()) == []


def test_join_twice_same_yta_409_other_yta_ok(park, unit_id):
    """Covers FR-4 + clarifications "Joining twice" + E6 + acceptance leg 3:
    a second join for the same unit+yta is 409 in ANY status — never a silent
    200; joining the OTHER yta-typ is always legal."""
    uid = unit_id("2/1")
    assert park.join(uid, "bil", "2026-01-05").status_code == 201
    dup = park.join(uid, "bil", "2026-02-02")
    assert_detail(dup, 409, "enheten finns redan i kön för den ytan")

    mc = park.join(uid, "mc", "2026-01-05")
    assert mc.status_code == 201, (mc.status_code, mc.text)
    assert mc.json()["yta"] == "mc"
    assert len(items_of(park.ko())) == 2


def test_rejoin_blocked_while_offered_or_kopplad_then_fresh_tail(park, unit_id):
    """Covers E1 + acceptance leg 3 ("also after erbjuden and after kopplad"):
    the 409 holds in the offered and kopplad postures; after Lämna kön the same
    unit may re-join — honestly at the TAIL (new id, new date)."""
    a, b = unit_id("2/1"), unit_id("2/2")
    assert park.join(a, "bil", "2026-01-05").status_code == 201
    plats = park.create_plats("P1", "bil", 25000).json()["id"]
    assert park.erbjud(plats).status_code == 201
    assert_detail(park.join(a, "bil", "2026-01-06"), 409,
                  "enheten finns redan i kön för den ytan")

    assert park.accept(plats).status_code == 200
    assert_detail(park.join(a, "bil", "2026-01-06"), 409,
                  "enheten finns redan i kön för den ytan")

    assert park.join(b, "bil", "2026-01-06").status_code == 201  # tail, still ko
    leave = park.delete_ko(items_of(park.ko(yta="bil"))[0]["id"])
    assert leave.status_code == 204, leave.text
    rejoin = park.join(a, "bil", "2026-03-01")
    assert rejoin.status_code == 201, rejoin.text
    order = [(it["beteckning"], it["anmald_datum"]) for it in items_of(park.ko(yta="bil"))]
    assert order == [("2/2", "2026-01-06"), ("2/1", "2026-03-01")], (
        "E1: after leaving, a re-join sits at the tail, never at its old seat: %r" % order)


def test_ko_order_datum_then_id_and_yta_filter(park, unit_id):
    """Covers FR-6 + acceptance leg 4: rows sort by anmald_datum first (later
    join date listed first in join order but LAST in GET), ties break by
    smaller row id; ?yta= filters; ?yta=båt is the pinned 422."""
    u1, u2 = unit_id("2/1"), unit_id("2/2")
    late = park.join(u2, "bil", "2026-02-01")      # joined FIRST, dated LATER
    early = park.join(u1, "bil", "2026-01-05")
    assert late.status_code == 201 and early.status_code == 201
    items = items_of(park.ko())
    assert [it["beteckning"] for it in items] == ["2/1", "2/2"], items

    # tie on anmald_datum -> smaller row id first (acceptance leg 4); the
    # later-dated row (joined FIRST, so smallest id) still sorts LAST by date
    u3 = unit_id("2/3")
    tie = park.join(u3, "bil", "2026-01-05")
    assert tie.status_code == 201, tie.text
    assert early.json()["id"] < tie.json()["id"], (early.json(), tie.json())
    ids = [it["id"] for it in items_of(park.ko())]
    assert ids == [early.json()["id"], tie.json()["id"], late.json()["id"]], (
        "FR-6: date first, id only as tie-break: %r" % ids)
    assert [it["beteckning"] for it in items_of(park.ko())] == ["2/1", "2/3", "2/2"]

    # yta asc: bil before mc regardless of dates
    park.join(u1, "mc", "2025-01-01")
    items = items_of(park.ko())
    ytor = [it["yta"] for it in items]
    assert ytor == ["bil", "bil", "bil", "mc"], ytor
    mc_only = items_of(park.ko(yta="mc"))
    assert [it["beteckning"] for it in mc_only] == ["2/1"], mc_only

    assert_detail(park.ko(yta="båt"), 422, "yta måste vara bil eller mc")
