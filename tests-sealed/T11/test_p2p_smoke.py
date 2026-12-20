"""PASS_TO_PASS — the existing surface still answers exactly as documented,
AND the two DELETE reference contracts are provably UNAFFECTED by the new
feature rows (spec §PASS_TO_PASS #2/#3: the member/unit 409 reference checks
gain NO arende condition — ansvarig/enhet are frozen strings by contract).

Shape-stability legs read the existing lists' key sets literally (the pinned
pre-existing contracts), not through the feature.
"""
import json

EXISTING_GETS = ("/api/units", "/api/members", "/api/rights", "/api/transactions",
                 "/api/kalkyl", "/api/granskning", "/api/redovisning/2024",
                 "/api/assumptions", "/api/bokslut")

UNIT_KEYS = {"id", "beteckning", "area_tal", "areal_m2", "rum", "vaning",
             "upplatelsetyp"}
TX_KEYS = {"id", "datum", "belopp", "riktning", "kategori", "beskrivning",
           "unit_id", "referens"}


def test_p2p_existing_routes_respond_and_no_store_everywhere(api, mk):
    """Covers PASS_TO_PASS #1 smoke + #3: every existing GET route still
    answers 200 with parseable JSON after the feature exists, and Cache-Control:
    no-store (MC 12963 middleware) applies to the NEW /api/arenden routes like
    every other /api/ response — including with feature rows on file."""
    mk(rubrik="P2P bakgrund", typ="fel")   # feature rows must exist during smoke
    for path in EXISTING_GETS:
        r = api.get(path)
        assert r.status_code == 200, (path, r.status_code, r.text[:200])
        try:
            json.loads(r.text)
        except ValueError:
            raise AssertionError(f"{path} did not return parseable JSON: {r.text[:200]}")
    for path in ("/api/units", "/api/arenden", "/api/arenden/förfallna"):
        assert api.get(path).headers.get("cache-control") == "no-store", (
            "P2P #3: no-store must apply to %s" % path)


def test_p2p_units_and_tx_list_shapes_byte_stable(api, mk):
    """Covers PASS_TO_PASS #1 (byte-shape): the seeded units list keeps its
    36 rows and exact key set; the transactions list keeps its items + sum keys
    and exact tx key set — with a feature ärende referencing a unit and a
    member on file (the add-on must not touch either roster shape)."""
    mk(rubrik="Formar refererar", typ="fel", enhet="1/1", ansvarig="Anna Lindqvist")
    units = api.get("/api/units").json()["items"]
    assert len(units) == 36 and all(set(u.keys()) == UNIT_KEYS for u in units), (
        "units list shape changed")
    txr = api.get("/api/transactions").json()
    assert {"items", "sum_inflow", "sum_outflow"} <= set(txr.keys()), sorted(txr)
    assert txr["items"], "seeded transactions must exist"
    assert all(set(t.keys()) == TX_KEYS for t in txr["items"]), (
        "transactions row shape changed")


def test_p2p_member_delete_contract_gains_no_arende_condition(api, mk):
    """Covers PASS_TO_PASS #2 + clarifications Q2 (frozen strings): a member
    who is referenced ONLY as an ärende's ansvarig string (no rättighet)
    deletes with 204 exactly like before T11 — the DELETE check counts RIGHTS,
    never arenden — and the ärende keeps its frozen name afterwards. The
    existing seeded 409 lane is asserted byte-exact too."""
    m = api.post("/api/members", json={"fornamn": "Anna", "efternamn": "EndastÄrende",
                                       "telefon": None, "epost": None,
                                       "inflyttad_date": "2021-06-01"})
    assert m.status_code == 201, (m.status_code, m.text[:300])
    mid = m.json()["id"]
    row = mk(rubrik="Referens fryst", typ="fel", ansvarig="Anna EndastÄrende")
    r = api.delete(f"/api/members/{mid}")
    assert r.status_code == 204, (
        "P2P #2: an arende reference must NOT block the existing member DELETE; "
        "got %s: %s" % (r.status_code, r.text[:300]))
    d = api.get(f"/api/arenden/{row['id']}")
    assert d.status_code == 200 and d.json()["ansvarig"] == "Anna EndastÄrende", (
        "Q2: the string is frozen — the delete does not cascade or rewrite")
    # Existing 409 lane byte-exact (seeded member #1 holds a rättighet).
    seeded = api.get("/api/members").json()["items"][0]["id"]
    r2 = api.delete(f"/api/members/{seeded}")
    assert r2.status_code == 409, r2.status_code
    assert r2.json() == {"detail": "medlemmen refereras av rättighet"}


def test_p2p_unit_delete_409_string_unchanged_with_arende_rows(api, mk):
    """Covers PASS_TO_PASS #2 unit half: the existing unit DELETE 409 string
    is byte-identical AFTER an arende references the unit — no arende wording
    may enter the reason (the string is pinned by the pre-existing contract)."""
    units = api.get("/api/units").json()["items"]
    u11 = next(u for u in units if u["beteckning"] == "1/1")
    mk(rubrik="Enhetsreferens", typ="fel", enhet="1/1")
    r = api.delete(f"/api/units/{u11['id']}")
    assert r.status_code == 409, r.status_code
    assert r.json() == {"detail": "enheten refereras av rättighet eller transaktioner"}, (
        "P2P #2: unit 409 body must stay byte-identical (no arende condition)")
