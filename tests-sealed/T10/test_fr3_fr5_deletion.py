"""FR-3 / FR-5 — the two deletion paths: place deleted (queue survives) and
queue row deleted (place frees). Covers acceptance legs 9–10, Worked example
step 9, and E3. The pinned readings (clarifications "Place deleted while
kopplad" / "Unit deleted while in kö"): the KÖ belongs to the households —
deleting the asphalt never erases anyone's seat, and never rewrites history:
anmald_datum and id are untouched, so the unit re-enters at its ORIGINAL
position (which can make it head again).
"""
from conftest import assert_detail, build_chain, items_of


def _ko_by_id(park):
    return {it["id"]: it for it in items_of(park.ko())}


def test_place_delete_kopplad_reverts_to_ko_and_reheads(park, unit_id):
    """Covers FR-3 + Worked example step 9 / acceptance leg 10: DELETE the
    kopplad place -> 204; the queue row SURVIVES as status "ko", plats_id
    null, SAME anmald_datum and id; FR-6 order re-heads it ahead of the later
    row; a new place offered now lands on the RE-HEADED row, not the other
    one; accept/tacka-nej on the deleted place 404 (E3)."""
    ids = build_chain(park, unit_id, upto=7)          # C kopplad(P1), D erbjuden(P2)
    r = park.delete_plats(ids["P1"])
    assert r.status_code == 204, (r.status_code, r.text)

    rows = _ko_by_id(park)
    assert ids["ko_C"] in rows, "FR-3: the kopplad row must SURVIVE its place"
    c = rows[ids["ko_C"]]
    assert (c["status"], c["plats_id"]) == ("ko", None), c
    assert c["anmald_datum"] == "2026-02-01" and c["unit_id"] == ids["C"], \
        "original seat is history — never rewritten: %r" % c

    order = [(it["beteckning"], it["status"], it["plats_id"])
             for it in items_of(park.ko())]
    assert order == [("2/3", "ko", None), ("2/4", "erbjuden", ids["P2"])], (
        "step 9: C re-heads ahead of D (2026-02-01 < 2026-03-01): %r" % order)

    assert_detail(park.accept(ids["P1"]), 404,
                  "inget erbjudande gäller för den platsen")
    assert_detail(park.neka(ids["P1"]), 404,
                  "inget erbjudande gäller för den platsen")

    p3 = park.create_plats("P3", "bil", 25000).json()["id"]
    r = park.erbjud(p3)
    assert r.status_code == 201, r.text
    assert r.json()["ko_id"] == ids["ko_C"], (
        "the freed unit is kö-HEAD again — the offer must find it there: %r" % r.json())


def test_place_delete_erbjuden_evaporates_offer_and_unknown_404(park, unit_id):
    """Covers FR-3 + E3 + acceptance leg 10 (erbjuden side): DELETE an
    offered place -> 204, the offer evaporates, the row reverts to "ko" at
    its original seat; unknown place id -> 404 "platsen finns inte"."""
    uid = unit_id("2/1")
    j = park.join(uid, "bil", "2026-01-05")
    ko_id = j.json()["id"]
    p1 = park.create_plats("P1", "bil", 25000).json()["id"]
    assert park.erbjud(p1).status_code == 201

    assert park.delete_plats(p1).status_code == 204
    row = _ko_by_id(park)[ko_id]
    assert (row["status"], row["plats_id"]) == ("ko", None), row
    assert row["anmald_datum"] == "2026-01-05", row
    assert items_of(park.plats()) == [], "the place row is gone"

    assert_detail(park.delete_plats(999999), 404, "platsen finns inte")


def test_leave_ko_row_204_and_unknown_404(park, unit_id):
    """Covers FR-5 + acceptance leg 9 (ko side): DELETE a plain ko row -> 204
    and it is gone from GET; unknown id -> 404 "ko-posten finns inte"."""
    uid = unit_id("2/1")
    ko_id = park.join(uid, "bil", "2026-01-05").json()["id"]
    r = park.delete_ko(ko_id)
    assert r.status_code == 204, (r.status_code, r.text)
    assert items_of(park.ko()) == []
    assert_detail(park.delete_ko(999999), 404, "ko-posten finns inte")
    assert_detail(park.delete_ko(ko_id), 404, "ko-posten finns inte")


def test_leave_kopplad_or_erbjuden_frees_place(park, unit_id):
    """Covers FR-5 + acceptance leg 9 (kopplad/erbjuden sides): Lämna kön in
    ANY status is 204 and frees the place back to "ledig" (offer included —
    deleting an erbjuden row evaporates that offer)."""
    a, b = unit_id("2/1"), unit_id("2/2")
    ko_a = park.join(a, "bil", "2026-01-01").json()["id"]
    ko_b = park.join(b, "bil", "2026-01-02").json()["id"]
    p1 = park.create_plats("P1", "bil", 25000).json()["id"]
    p2 = park.create_plats("P2", "bil", 25000).json()["id"]
    assert park.erbjud(p1).status_code == 201     # -> A
    assert park.accept(p1).status_code == 200      # A kopplad
    assert park.erbjud(p2).status_code == 201      # -> B erbjuden

    assert park.delete_ko(ko_a).status_code == 204
    plats = {it["nummer"]: it for it in items_of(park.plats())}
    assert (plats["P1"]["status"], plats["P1"]["unit_id"],
            plats["P1"]["beteckning"]) == ("ledig", None, None), plats["P1"]

    assert park.delete_ko(ko_b).status_code == 204
    plats = {it["nummer"]: it for it in items_of(park.plats())}
    assert plats["P2"]["status"] == "ledig", plats["P2"]
    assert items_of(park.ko()) == []
