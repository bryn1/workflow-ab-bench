"""Acceptance row #17 — middleware and door posture inherited by the new
routes (spec §Context, pins P-9 + §Boot contract door posture).

The suite runs in the collection posture with the door ARMED (SYRSAN_DOOR_TOKEN
set; conftest). Therefore: every /api/ response — including the new
/api/uthyrning* routes — carries Cache-Control: no-store (the NoStoreApi
middleware is keyed on the "/api/" path substring; the new routes inherit it
with zero work), and a COOKIELESS request to a new route gets the same 401 door
page as any existing route.
"""


def test_no_store_header_on_new_routes(api):
    """Covers acceptance #17 first leg (P-9): a GET /api/uthyrning/utrymmen
    response carries Cache-Control: no-store, like every other /api/ route."""
    for path in ("/api/uthyrning/utrymmen", "/api/uthyrning/bokningar"):
        r = api.get(path)
        assert r.status_code == 200, (path, r.status_code)
        assert r.headers.get("cache-control") == "no-store", (
            "%s: Cache-Control %r != 'no-store'" % (path, r.headers.get("cache-control")))


def test_door_401_page_on_new_routes_parity(api):
    """Covers acceptance #17 second leg: with the door env SET (this suite's
    posture), an UNAUTHENTICATED (cookie-less) request to a NEW route answers
    the SAME 401 door page as an existing route — proving the /api/uthyrning*
    routes sit BEHIND the door like all others (they must not leak data
    pre-auth). Screening FIX-6: acceptance #17 pins "the same 401 door page as
    any existing route" and never pins the door page's bytes, so the claim is
    asserted as BYTE PARITY between the two live pages — the previous leg
    hard-coded a clone-derived title string the spec does not pin (day-0
    false-red risk if the clone's wording drifts) and never compared the two
    pages, which is the actual spec claim."""
    new = api.cookieless("/api/uthyrning/utrymmen")
    existing = api.cookieless("/api/units")
    assert new.status_code == existing.status_code == 401, (
        (new.status_code, existing.status_code, new.text[:200]))
    assert new.text == existing.text, (
        "the spec pins the SAME door page; new=%r existing=%r"
        % (new.text[:400], existing.text[:400]))
    # no leakage: the door page must not contain the utrymmen payload shape:
    assert '"items"' not in new.text, new.text[:300]
