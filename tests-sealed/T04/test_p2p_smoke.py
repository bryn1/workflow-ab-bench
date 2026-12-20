"""PASS_TO_PASS — smoke that the existing surface still answers as documented.

These are read-only liveness rows over routes the spec's PASS_TO_PASS section
lists as pre-existing contracts. T04 must not break them; each must answer 200
with parseable JSON on a fresh seed. (This is a smoke layer, not a re-test of
their full contracts — the existing test files own those.)"""
import json


def _assert_200_json(api, path):
    r = api.get(path)
    assert r.status_code == 200, (path, r.status_code, r.text[:200])
    try:
        return json.loads(r.text)
    except ValueError:
        raise AssertionError(f"{path} did not return parseable JSON: {r.text[:200]}")


def test_p2p_smoke_existing_api_routes(api):
    """Covers PASS_TO_PASS #2: the pre-existing GET routes keep their contract and
    still answer 200 with JSON after the T04 changes."""
    for path in ("/api/units", "/api/members", "/api/rights",
                 "/api/transactions", "/api/redovisning/2024", "/api/assumptions"):
        _assert_200_json(api, path)


def test_p2p_smoke_spa_shell_served(api):
    """Covers PASS_TO_PASS #4: the SPA shell is still served unmodified — GET / is
    a 200 HTML document that wires up at least one module script."""
    r = api.get("/")
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert "<script" in r.text.lower(), "SPA shell does not load any script tag"
