"""FR-7 / FR-8 / FR-9 — the offer engine: head-targeting, accept, decline+rotation.

THE core of T10. Covers acceptance legs 5–8, the normative Worked example
(steps 0–6 as ONE test, exactly as the spec's acceptance surface #5 demands),
and E2/E4. Rotation is server-side and automatic: the declining row is DELETED
and the SAME place goes to the next `ko` row in FR-6 order (clarifications
"What tacka nej means").
"""
from conftest import assert_detail, items_of


def test_worked_example_steps_0_to_6(park, unit_id):
    """Covers the Worked example steps 0–6 / acceptance leg 5 as one chain:
    offer targets head B (exact 201 body); B declines (200 exact rotated_till
    A, B's row gone); A declines (rotate to C); C accepts (200 "kopplad");
    offering P2 now 409 TOM; platser shows P1 kopplad with C, P2 ledig."""
    a, b, c = unit_id("2/1"), unit_id("2/2"), unit_id("2/3")

    p1 = park.create_plats("P1", "bil", 25000).json()["id"]          # step 0
    p2 = park.create_plats("P2", "bil", 25000).json()["id"]
    jb = park.join(b, "bil", "2026-01-05")                            # step 1
    ja = park.join(a, "bil", "2026-01-10")
    jc = park.join(c, "bil", "2026-02-01")
    assert (jb.status_code, ja.status_code, jc.status_code) == (201, 201, 201)
    ko_b, ko_a, ko_c = jb.json()["id"], ja.json()["id"], jc.json()["id"]
    assert [(it["beteckning"], it["status"]) for it in items_of(park.ko())] == [
        ("2/2", "ko"), ("2/1", "ko"), ("2/3", "ko")]

    r = park.erbjud(p1)                                               # step 2
    assert r.status_code == 201, r.text
    assert r.json() == {"plats_id": p1, "yta": "bil", "ko_id": ko_b,
                        "unit_id": b, "beteckning": "2/2",
                        "status": "erbjuden"}, r.json()
    assert [(it["status"], it["plats_id"]) for it in items_of(park.ko())] == [
        ("erbjuden", p1), ("ko", None), ("ko", None)]

    r = park.neka(p1)                                                 # step 3
    assert r.status_code == 200, r.text
    assert r.json() == {"frangagen_ko_id": ko_b,
                        "rotated_till": {"ko_id": ko_a, "unit_id": a,
                                         "beteckning": "2/1"}}, r.json()
    items = items_of(park.ko())
    assert [it["id"] for it in items] == [ko_a, ko_c], (
        "E4: the declining row is DELETED, rotation never revisits it: %r" % items)
    assert (items[0]["status"], items[0]["plats_id"]) == ("erbjuden", p1)

    r = park.neka(p1)                                                 # step 4
    assert r.status_code == 200, r.text
    assert r.json() == {"frangagen_ko_id": ko_a,
                        "rotated_till": {"ko_id": ko_c, "unit_id": c,
                                         "beteckning": "2/3"}}, r.json()

    r = park.accept(p1)                                               # step 5
    assert r.status_code == 200, r.text
    assert r.json() == {"plats_id": p1, "ko_id": ko_c, "unit_id": c,
                        "beteckning": "2/3", "status": "kopplad"}, r.json()
    assert [(it["id"], it["status"]) for it in items_of(park.ko())] == [
        (ko_c, "kopplad")], "the kopplad row STAYS listed in GET ko (step 5)"

    assert_detail(park.erbjud(p2), 409, "kön för den ytan är tom")    # step 6

    platser = {it["nummer"]: it for it in items_of(park.plats())}     # step 6 readback
    assert platser["P1"]["status"] == "kopplad" and platser["P1"]["unit_id"] == c \
        and platser["P1"]["beteckning"] == "2/3", platser["P1"]
    assert platser["P2"] == {"id": p2, "nummer": "P2", "yta": "bil",
                             "manadsavgift_ore": 25000, "status": "ledig",
                             "unit_id": None, "beteckning": None}, platser["P2"]


def test_offer_guards_404_and_not_ledig(park, unit_id):
    """Covers FR-7 + acceptance leg 6 + E2: unknown plats_id 404 (pinned
    string); a second offer onto the erbjuden place and an offer onto the
    kopplad place are BOTH 409 "platsen är inte ledig" — and a failed offer
    changes nothing in the DB."""
    assert_detail(park.erbjud(999999), 404, "platsen finns inte")

    uid = unit_id("2/1")
    park.join(uid, "bil", "2026-01-05")
    p1 = park.create_plats("P1", "bil", 25000).json()["id"]
    assert park.erbjud(p1).status_code == 201

    # E2: the 409 on the already-erbjuden place changes nothing —
    # compare against the posture IMMEDIATELY before the failed call.
    ko_pre = items_of(park.ko())
    plats_pre = items_of(park.plats())
    assert_detail(park.erbjud(p1), 409, "platsen är inte ledig")      # erbjuden
    assert items_of(park.ko()) == ko_pre and items_of(park.plats()) == plats_pre, \
        "E2: a failed offer changes nothing in the DB"

    assert park.accept(p1).status_code == 200                          # -> kopplad
    ko_pre2 = items_of(park.ko())
    plats_pre2 = items_of(park.plats())
    assert_detail(park.erbjud(p1), 409, "platsen är inte ledig")      # kopplad
    assert items_of(park.ko()) == ko_pre2 and items_of(park.plats()) == plats_pre2, \
        "E2: ditto on the kopplad side"


def test_parallel_offers_rotate_independently(park, unit_id):
    """Covers clarifications "One place per yta, offers one at a time": two
    places offered side-by-side go to the first TWO waiting rows; a decline on
    one place rotates only its OWN chain past the decliner — the other offer
    is untouched."""
    u = [unit_id("2/%d" % i) for i in (1, 2, 3, 4)]
    bets = ["2/1", "2/2", "2/3", "2/4"]
    dates = ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04"]
    ko_ids = []
    for uid, bet, dat in zip(u, bets, dates):
        r = park.join(uid, "bil", dat)
        assert r.status_code == 201, (bet, r.text)
        ko_ids.append(r.json()["id"])
    p1 = park.create_plats("P1", "bil", 25000).json()["id"]
    p2 = park.create_plats("P2", "bil", 25000).json()["id"]

    r1 = park.erbjud(p1)
    assert r1.status_code == 201 and r1.json()["ko_id"] == ko_ids[0], r1.json()
    r2 = park.erbjud(p2)
    assert r2.status_code == 201 and r2.json()["ko_id"] == ko_ids[1], \
        "the second side-by-side offer goes to the NEXT ko row: %r" % r2.json()

    r = park.neka(p1)
    assert r.status_code == 200, r.text
    assert r.json() == {"frangagen_ko_id": ko_ids[0],
                        "rotated_till": {"ko_id": ko_ids[2], "unit_id": u[2],
                                         "beteckning": "2/3"}}, r.json()
    by_id = {it["id"]: it for it in items_of(park.ko())}
    assert ko_ids[0] not in by_id, "decliner deleted (E4)"
    assert (by_id[ko_ids[1]]["status"], by_id[ko_ids[1]]["plats_id"]) == (
        "erbjuden", p2), "P2's offer must not move"
    assert (by_id[ko_ids[2]]["status"], by_id[ko_ids[2]]["plats_id"]) == (
        "erbjuden", p1)
    assert (by_id[ko_ids[3]]["status"], by_id[ko_ids[3]]["plats_id"]) == ("ko", None)


def test_accept_requires_active_offer_and_second_404(park, unit_id):
    """Covers FR-8 + acceptance leg 7: accept without an active offer is 404
    (pinned string) — even with a full kö and a ledig place; a second accept
    on the same place 404s (the offer no longer is active)."""
    uid = unit_id("2/1")
    p1 = park.create_plats("P1", "bil", 25000).json()["id"]
    assert_detail(park.accept(p1), 404, "inget erbjudande gäller för den platsen")

    park.join(uid, "bil", "2026-01-05")
    assert_detail(park.accept(999999), 404, "inget erbjudande gäller för den platsen")

    assert park.erbjud(p1).status_code == 201
    assert park.accept(p1).status_code == 200
    assert_detail(park.accept(p1), 404, "inget erbjudande gäller för den platsen")


def test_decline_requires_active_offer_on_live_place(park, unit_id):
    """Covers FR-9's guard leg (screen F3): tacka-nej on a LIVE ledig place
    with no active offer is the 404 with the byte-exact accept-guard message —
    even with a populated kö where the place would be a valid offer target
    (the guard must not fall through into rotation); unknown plats_id shares
    that 404 message (endpoint summary "same accept-guard message"); and a
    neka after the offer was consumed by accept (row kopplad) 404s too —
    the previously-tested neka-404 existed only on a DELETED place."""
    uid = unit_id("2/1")
    park.join(uid, "bil", "2026-01-05")            # kö populated; P1 would be offerable
    p1 = park.create_plats("P1", "bil", 25000).json()["id"]

    assert_detail(park.neka(p1), 404,
                  "inget erbjudande gäller för den platsen")   # live ledig place, no offer
    assert_detail(park.neka(999999), 404,
                  "inget erbjudande gäller för den platsen")   # unknown plats_id

    assert park.erbjud(p1).status_code == 201
    assert park.accept(p1).status_code == 200                   # offer consumed -> kopplad
    assert_detail(park.neka(p1), 404,
                  "inget erbjudande gäller för den platsen")


def test_decline_empty_queue_rotates_to_null(park, unit_id):
    """Covers FR-9 + acceptance leg 8 + E4: declining the LAST waiting row is
    a SUCCESS 200 with rotated_till null; the place is "ledig" again and the
    row is gone; a later accept on the evaporated offer is 404."""
    uid = unit_id("2/1")
    park.join(uid, "bil", "2026-01-05")
    p1 = park.create_plats("P1", "bil", 25000).json()["id"]
    assert park.erbjud(p1).status_code == 201

    r = park.neka(p1)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["rotated_till"] is None, body
    assert set(body) == {"frangagen_ko_id", "rotated_till"}, body
    assert items_of(park.ko()) == [], "E4: the declining row is deleted"
    plats = {it["nummer"]: it for it in items_of(park.plats())}
    assert plats["P1"]["status"] == "ledig" and plats["P1"]["unit_id"] is None, plats
    assert_detail(park.accept(p1), 404, "inget erbjudande gäller för den platsen")


def test_offer_never_skips_to_later_yta(park, unit_id):
    """Covers FR-7's targeting pin + clarification "One place per yta": the
    offer for a mc place goes to the head of the MC kö only — a bil kö row
    earlier in global order is not offerable for an mc place; the yta whose kö
    is empty gets the TOM 409 (E2)."""
    a, b = unit_id("2/1"), unit_id("2/2")
    assert park.join(a, "bil", "2026-01-01").status_code == 201
    assert park.join(b, "mc", "2026-01-02").status_code == 201
    pmc = park.create_plats("M1", "mc", 12500).json()["id"]
    r = park.erbjud(pmc)
    assert r.status_code == 201, r.text
    assert r.json() == {"plats_id": pmc, "yta": "mc",
                        "ko_id": items_of(park.ko(yta="mc"))[0]["id"],
                        "unit_id": b, "beteckning": "2/2",
                        "status": "erbjuden"}, r.json()

    pboatfree = park.create_plats("M2", "mc", 12500).json()["id"]
    assert_detail(park.erbjud(pboatfree), 409, "kön för den ytan är tom")
