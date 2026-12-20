"""FR-11 + acceptance legs 13–14 + PASS_TO_PASS spot legs.

* Persistence: rows live in the BOSTADSRATT_DB file and survive a restart
  (leg 13, via the spawn_server same-file extra server).
* /api/seed/reset ALSO wipes the two parking tables (FR-11/E9).
* Money is öre-integer end-to-end (leg 14) — no float enters or leaves.
* P2P spot: the existing routes keep answering, and the existing unit/member
  DELETE 409 rules are UNTOUCHED after parking feature rows exist (the
  parking rows must never enter either check — spec §Context "Existing
  deletion contract" + Non-goals).
"""
import json

from conftest import assert_detail, build_chain, detail_of, items_of

_NEW_UNIT = {"beteckning": "9/9", "area_tal": 271, "areal_m2": 65.0,
             "rum": 3, "vaning": 9, "upplatelsetyp": "treva"}


def _register_unit(api, **overrides):
    body = dict(_NEW_UNIT, **overrides)
    resp = api.post("/api/units", json=body)
    assert resp.status_code == 201, (resp.status_code, resp.text)
    return resp.json()


def test_persistence_new_server_same_db(park, api, wfab_db, spawn_server, unit_id):
    """Covers FR-11 + acceptance leg 13 (restart): after the worked-example
    chain, a NEW server process on the SAME DB file serves the identical
    platser and kö — rows live in SQLite, not in process memory."""
    build_chain(park, unit_id, upto=7)
    plats_before = items_of(park.plats())
    ko_before = items_of(park.ko())
    assert plats_before and ko_before, "chain posture expected before restart"

    api2 = spawn_server(wfab_db)
    p2 = api2.get_json("/api/parkering/platser")
    k2 = api2.get_json("/api/parkering/ko")
    assert p2["items"] == plats_before, (
        "a restarted server must serve the same register: %r" % p2["items"])
    assert k2["items"] == ko_before, (
        "a restarted server must serve the same kö: %r" % k2["items"])


def test_seed_reset_wipes_parking(park, api, unit_id):
    """Covers FR-11 + E9 + acceptance leg 13 (reset): after a reset, platser
    and ko are empty and statistik is the fixed zero-shape again — the wipe
    was EXTENDED to the two new tables, and the existing 36-unit seed is
    restored unchanged."""
    build_chain(park, unit_id, upto=7)
    assert api.post("/api/seed/reset").status_code == 200
    assert items_of(park.plats()) == []
    assert items_of(park.ko()) == []
    body = park.statistik(as_of="2026-03-15").json()
    assert body["platser"] == [
        {"yta": "bil", "antal_platser": 0, "antal_kopplade": 0,
         "antal_erbjudna": 0, "antal_lediga": 0, "belaggning_pct": 0.0},
        {"yta": "mc", "antal_platser": 0, "antal_kopplade": 0,
         "antal_erbjudna": 0, "antal_lediga": 0, "belaggning_pct": 0.0}]
    assert body["kor"] == [
        {"yta": "bil", "antal_i_ko": 0, "vantetid_dagar_max": 0,
         "vantetid_dagar_medel": 0.0},
        {"yta": "mc", "antal_i_ko": 0, "vantetid_dagar_max": 0,
         "vantetid_dagar_medel": 0.0}]
    assert len(items_of(api.get("/api/units"))) == 36


def test_money_ore_integer_exactness(park):
    """Covers leg 14 + clarifications "Money is integer öre": 25050 enters as
    an int and echoes as the int 25050 in POST and GET — no float, no
    rounding; the bokföring keeps its REAL-kr money and is never touched."""
    r = park.create_plats("P1", "bil", 25050)
    assert r.status_code == 201, r.text
    assert r.json()["manadsavgift_ore"] == 25050
    assert isinstance(r.json()["manadsavgift_ore"], int)

    raw = park.plats()
    assert "25050" in raw.text, raw.text        # wire format: bare integer
    assert "25050.0" not in raw.text, raw.text  # never float-drifted
    it = items_of(raw)[0]
    assert it["manadsavgift_ore"] == 25050
    assert isinstance(it["manadsavgift_ore"], int) and not isinstance(
        it["manadsavgift_ore"], bool)

    zero = park.create_plats("P0", "mc", 0)     # öre >= 0 is legal (FR-1/DDL)
    assert zero.status_code == 201, zero.text
    assert zero.json()["manadsavgift_ore"] == 0


def _assert_200_json(api, path):
    r = api.get(path)
    assert r.status_code == 200, (path, r.status_code, r.text[:200])
    try:
        return json.loads(r.text)
    except ValueError:
        raise AssertionError(f"{path} did not return parseable JSON: {r.text[:200]}")


def test_p2p_smoke_existing_routes_after_parking_rows(api, park):
    """Covers PASS_TO_PASS #2 (smoke layer): with parking feature rows live,
    the pre-existing GET routes keep answering 200 with JSON and the SPA
    shell still serves."""
    park.create_plats("P1", "bil", 25000)
    for path in ("/api/units", "/api/members", "/api/rights",
                 "/api/transactions", "/api/redovisning/2024", "/api/assumptions"):
        _assert_200_json(api, path)
    r = api.get("/")
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert "<script" in r.text.lower(), "SPA shell does not load any script tag"


def test_p2p_unit_delete_rules_untouched_with_parking_rows(api, park, unit_id):
    """Covers PASS_TO_PASS #2 (deletion contract): AFTER kö rows + place
    links exist, DELETE /api/units/{id} keeps its byte-identical rule —
    a unit referenced by transactions still 409s with the pinned string
    (parking never enters the check, and here a kopplad link sits on it), and
    an unreferenced unit still deletes 204 even with a live kö row + kopplad
    place of its own. The premise is BY CONSTRUCTION (screen F2): the tx that
    blocks is created in THIS test via POST /api/transactions, and the
    "unreferenced" unit is a fresh POST /api/units row — no reliance on which
    seeded units carry tx (the spec pins "transactions 2023–2025" but never
    which units they reference)."""
    p1 = park.create_plats("P1", "bil", 25000).json()["id"]
    p2 = park.create_plats("P2", "bil", 25000).json()["id"]

    ref_id = unit_id("2/1")                    # any unit; made referenced below
    tx = api.post("/api/transactions", json={
        "datum": "2026-01-01", "belopp": 1.234e3, "riktning": "inflow",
        "kategori": "avgift", "beskrivning": "wfab T10 p2p reference probe",
        "unit_id": ref_id})
    assert tx.status_code == 201, (tx.status_code, tx.text)  # tx-referenced by construction

    ko_ref = park.join(ref_id, "bil", "2026-01-01").json()["id"]
    assert park.erbjud(p1).status_code == 201
    assert park.accept(p1).status_code == 200  # ref_id kopplad on P1

    blocked = api.delete(f"/api/units/{ref_id}")
    assert_detail(blocked, 409,
                  "enheten refereras av rättighet eller transaktioner")

    fresh = _register_unit(api)                # brand-new row: no rights/tx on it
    park.join(fresh["id"], "bil", "2026-01-02")
    assert park.erbjud(p2).status_code == 201
    assert park.accept(p2).status_code == 200  # fresh kopplad on P2
    gone = api.delete(f"/api/units/{fresh['id']}")
    assert gone.status_code == 204, (gone.status_code, gone.text)
    assert ko_ref in {it["id"] for it in items_of(park.ko())}, \
        "the referenced unit's kö row must be untouched by all of this"


def test_p2p_member_delete_rule_untouched(api, park):
    """Covers PASS_TO_PASS #2 (members side): the member DELETE rule is
    parking-agnostic — a member referenced by a right is still NOT deletable
    (409) while parking rows exist; an unreferenced member still deletes 204.

    Screen F1 fix: the referenced member is resolved DYNAMICALLY from
    GET /api/rights (the spec guarantees no particular member index is
    right-referenced, so picking members[0] could punish a valid impl); and
    the assertion is per the spec's P2P wording ONLY — the member-side 409
    detail string is spec-silent, so it is deliberately NOT pinned here. The
    app's documented error shape (spec §Context: 409 carries a
    {"detail": "<svensk string>"}) is still checked, without pinning content."""
    park.create_plats("P1", "bil", 25000)
    rights = items_of(api.get("/api/rights"))
    referenced = sorted({r["member_id"] for r in rights})
    assert referenced, "canonical seed ships rights; after seed/reset at least " \
        "one member must be referenced by one (resolve dynamically, never by index)"
    blocked = api.delete("/api/members/%d" % referenced[0])
    assert blocked.status_code == 409, (blocked.status_code, blocked.text[:400])
    det = detail_of(blocked)                   # documented error shape, string unpinned
    assert isinstance(det, str) and det.strip(), \
        "409 must carry a non-empty {\"detail\": ...} string: %s" % blocked.text[:400]

    m = api.post("/api/members", json={"fornamn": "Test", "efternamn": "Testsson",
                                       "inflyttad_date": "2026-01-01"})
    assert m.status_code == 201, m.text
    gone = api.delete("/api/members/%d" % m.json()["id"])
    assert gone.status_code == 204, (gone.status_code, gone.text)
