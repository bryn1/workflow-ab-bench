"""PASS_TO_PASS — the existing surface still answers as documented, and docs
stay true.

Read-only liveness rows over the routes the spec's PASS_TO_PASS §2 lists
(T04 posture: a smoke layer, not a re-test of their full contracts — the
existing test files own those), the existing unit-DELETE 409 reference check
(the row T13 must NOT extend, FR-1), and the docs-backticks leg for FR-9's
"docs/ARCHITECTURE.md is EXTENDED, no existing pinned row is rewritten"
(PASS_TO_PASS #5) — read from the app dir the harness handed us
(WFAB_APP_DIR), docs are not served over HTTP.
"""
import json
import os


def _assert_200_json(api, path, params=None):
    r = api.get(path, params=params)
    assert r.status_code == 200, (path, params, r.status_code, r.text[:200])
    try:
        return json.loads(r.text)
    except ValueError:
        raise AssertionError(f"{path} did not return parseable JSON: {r.text[:200]}")


def test_p2p_smoke_existing_api_routes_and_shell(api):
    """Covers PASS_TO_PASS #2 + #4: the pre-existing GET routes keep their
    contract and still answer 200 with JSON after the T13 changes, incl. a
    documented filter combination, and the SPA shell is still served as a 200
    HTML document that wires up at least one module script."""
    for path in ("/api/units", "/api/members", "/api/rights",
                 "/api/transactions", "/api/redovisning/2024",
                 "/api/redovisning/2023", "/api/assumptions"):
        _assert_200_json(api, path)
    # a documented filter combination on the existing transactions list: the
    # BARE month 1–12 leniency pinned by spec E6 ("the existing transactions
    # filter keeps accepting bare 1–12"); the YYYY-MM form on this filter is
    # pinned nowhere in the corpus, so the bare leg carries this row.
    _assert_200_json(api, "/api/transactions", params={"ar": "2024", "manad": "6"})

    r = api.get("/")
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert "<script" in r.text.lower(), "SPA shell does not load any script tag"


def test_p2p_unit_delete_409_counts_only_rights_and_tx(api):
    """Covers PASS_TO_PASS #2 + FR-1: DELETE /api/units/1 (seeded rights
    reference) still answers the existing 409 reference-check contract — a
    unit REFERENCED by rights is 409 whether or not laddning rows exist;
    T13 must not have extended the check to its own tables."""
    resp = api.delete("/api/units/1")
    assert resp.status_code == 409, (resp.status_code, resp.text)
    assert "refereras" in resp.json()["detail"], resp.text


def test_p2p_docs_architecture_extended_not_rewritten():
    """Covers PASS_TO_PASS #5 / FR-9 docs row: docs/ARCHITECTURE.md is
    EXTENDED — a new router row names `app/r_laddning.py` and the new endpoint
    rows are appended — while the pre-existing pinned rows (r_tx.py,
    r_units.py, the bulk-avgift row) are still present verbatim (no rewrite)."""
    docs_path = os.path.join(os.environ["WFAB_APP_DIR"], "docs",
                             "ARCHITECTURE.md")
    assert os.path.isfile(docs_path), docs_path
    with open(docs_path, encoding="utf-8") as fh:
        docs = fh.read()
    assert "r_laddning.py" in docs, "FR-9: no new router row for app/r_laddning.py"
    assert "/api/laddning/statistik" in docs, \
        "FR-9: new endpoints not appended to the pinned API table"
    for pinned in ("`app/r_tx.py`", "`app/r_units.py`",
                   "`/api/transactions/bulk-avgift`", "`/api/seed/reset`"):
        assert pinned in docs, f"existing pinned doc row rewritten: {pinned!r}"
