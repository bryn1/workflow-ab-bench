"""FR-12 — docs/ARCHITECTURE.md stays true: the new API rows land in the
PINNED API table (T03's recorded idiom, MC 13495 P3: prose pasting must not
pass — each endpoint must appear on a Markdown table row).

Doc-form tolerance (recorded decision, same as the sealed T03 suite): the
existing API table documents paths WITHOUT the /api prefix in backtick form
(`GET `/units``), so a new row in backtick `/arenden...` form is accepted
alongside the full `/api/arenden...` form. The "no existing pinned row was
rewritten" half of FR-12 is a diff-level property — a recorded freeze-level
gap, not checkable by a sealed black-box leg.
"""
import os
import re


def _api_table_text():
    app_dir = os.environ.get("WFAB_APP_DIR")
    assert app_dir, "WFAB_APP_DIR required to locate docs/ARCHITECTURE.md"
    path = os.path.join(app_dir, "docs", "ARCHITECTURE.md")
    assert os.path.isfile(path), "expected docs/ARCHITECTURE.md in the app repo"
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    return "\n".join(ln.strip() for ln in text.splitlines()
                     if ln.strip().startswith("|"))


def test_fr12_docs_api_table_gains_arenden_rows():
    """Covers FR-12: table rows (lines starting with '|') document the new
    list/detail, the förfallna view, the status-transition POST and the DELETE
    — endpoint PATHS on table rows, in either documented form — AND the
    router-module row FR-12 names beside the API rows."""
    table = _api_table_text()
    rows = table.splitlines()
    assert ("/api/arenden" in table or "`/arenden" in table), (
        "FR-12: /api/arenden must appear on an API-table row (not merely in "
        "prose)")
    assert "/arenden/förfallna" in table, (
        "FR-12: the förfallna endpoint must land on an API-table row "
        "(substring works for both documented forms)")
    # status route: /arenden/{id}/status in any parameter spelling ({id},{aid})
    assert re.search(r"/arenden/\{[^}]+\}/status", table), (
        "FR-12: the status-transition route must land on an API-table row")
    # F13 FIX-2 needle 1 — the DELETE route row: a table row carrying both a
    # DELETE method marker and the detail path /arenden/{...} (either
    # documented form). The list/create row alone must NOT satisfy FR-12.
    detail_path = re.compile(r"/arenden/\{[^}]+\}")
    delete_row = next(
        (ln for ln in rows
         if re.search(r"\bDELETE\b", ln, re.IGNORECASE) and detail_path.search(ln)),
        None)
    assert delete_row is not None, (
        "FR-12: the DELETE /api/arenden/{aid} route must land on its own "
        "API-table row (a row with a DELETE marker + the detail path)")
    # F13 FIX-2 needle 2 — the router-module row: FR-12 names "a router-module
    # row and the new API rows"; the module row is a table row naming the new
    # Python router module (a *arenden*.py filename in backticks or bare).
    module_row = next(
        (ln for ln in rows
         if re.search(r"[\w/]*arenden[\w]*\.py\b", ln)),
        None)
    assert module_row is not None, (
        "FR-12: a router-module row (the new app/*arenden*.py module) must "
        "land in the docs table beside the new API rows")
