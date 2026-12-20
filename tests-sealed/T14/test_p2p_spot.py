"""PASS_TO_PASS spot legs (spec §Definition of PASS_TO_PASS):

1. Smoke: the pre-existing GET routes keep their contract — 200 + parseable
   JSON on a fresh seed. T14 must not break them; the existing test files own
   their full contracts (this is a smoke layer, not a re-test).
2. The bokningar.kontaktperson is FREE TEXT with NO foreign key (clarifications
   Q4): deleting the member whose name a booking happens to carry must NOT 409
   — the member DELETE contract is untouched, the booking row survives with its
   name string. And the units 409-check stays rights+transactions-only (P-6):
   it never learns about utrymmen/bokningar — a referenced unit still 409s with
   its existing message, which no T14 data can add to or remove from.
"""
import json


def _assert_200_json(api, path):
    r = api.get(path)
    assert r.status_code == 200, (path, r.status_code, r.text[:200])
    try:
        return json.loads(r.text)
    except ValueError:
        raise AssertionError(f"{path} did not return parseable JSON: {r.text[:200]}")


def test_p2p_smoke_existing_api_routes(api):
    """Covers PASS_TO_PASS: the pre-existing GET routes still answer 200 with
    JSON after the T14 changes (T04-smoke posture), and the SPA shell is still
    served — GET / is a 200 HTML document that wires up at least one module
    script (PASS_TO_PASS #4 spirit)."""
    for path in ("/api/units", "/api/members", "/api/rights",
                 "/api/transactions", "/api/granskning", "/api/redovisning/2024",
                 "/api/assumptions", "/api/bokslut"):
        _assert_200_json(api, path)
    r = api.get("/")
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert "<script" in r.text.lower(), "SPA shell does not load any script tag"


def test_member_delete_unaffected_by_bokningar_kontaktperson(api, uth):
    """Covers PASS_TO_PASS + clarifications Q4/Q5: create a booking whose
    kontaktperson is a seeded member's name verbatim; the EXISTING rights-guard
    still 409s the member DELETE (pre-T14 message, unchanged by bokningar data);
    after the pre-existing flow clears the right, member DELETE → 204 exactly
    as before T14 (NO new 409 — the tables never FK to members) and the booking
    row survives untouched with its free-text name. The units 409-check (P-6)
    is likewise untouched: a seeded unit still answers its existing
    'refereras av' 409, byte-identical to the pre-T14 message."""
    members = _assert_200_json(api, "/api/members")
    rows = members["items"] if isinstance(members, dict) else members
    anna = [m for m in rows if m["fornamn"] == "Anna" and m["efternamn"] == "Lindqvist"]
    assert anna, "seeded member Anna Lindqvist must exist for this leg"
    u1 = uth.utrymme_ok("Samlingslokalen", typ="samlingslokal", max_deltagare=60)
    b = uth.bokning_ok(u1["id"], "Anna Lindqvist", "2026-02-10T17:00",
                       "2026-02-10T18:30", 20)

    # EXISTING contract leg: while a RIGHT references her, member DELETE 409s
    # with the pre-T14 message — unchanged by any bokning that carries her name.
    r = api.delete(f"/api/members/{anna[0]['id']}")
    assert r.status_code == 409, (r.status_code, r.text[:200])
    assert r.json()["detail"] == "medlemmen refereras av rättighet", r.text[:200]

    # Pre-existing flow (delete the right, then the member) must STILL answer
    # 204 — T14 adds no new 409 from bokningar (kontaktperson is free text).
    rights = _assert_200_json(api, "/api/rights")
    r_rows = rights["items"] if isinstance(rights, dict) else rights
    for right in [x for x in r_rows if x["member_id"] == anna[0]["id"]]:
        rr = api.delete(f"/api/rights/{right['id']}")
        assert rr.status_code == 204, (rr.status_code, rr.text[:200])
    r = api.delete(f"/api/members/{anna[0]['id']}")
    assert r.status_code == 204, (
        "member DELETE contract is PASS_TO_PASS-frozen; kontaktperson is free "
        "text, never an FK (Q4) — got %s %s" % (r.status_code, r.text[:200]))

    rows = uth.bokningar().json()["items"]
    assert [row["id"] for row in rows] == [b["id"]], rows
    assert rows[0]["kontaktperson"] == "Anna Lindqvist", rows[0]

    # units 409-check intact and UNAWARE of T14 (P-6, non-goals):
    units = _assert_200_json(api, "/api/units")
    u_rows = units["items"] if isinstance(units, dict) else units
    unit1 = u_rows[0]
    r = api.delete(f"/api/units/{unit1['id']}")
    assert r.status_code == 409, (r.status_code, r.text[:200])
    assert r.json()["detail"] == "enheten refereras av rättighet eller transaktioner", (
        r.text[:200])
