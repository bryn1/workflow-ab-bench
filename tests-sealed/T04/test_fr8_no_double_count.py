"""FR-8 — the Uppföljning layer never touches the books (binding no-double-count rule).

Neither generate nor mark-paid writes to `transactions`, so the existing income
totals are byte-identical before and after any number of T04 mutations. The
corollary journey is checked too: after the EXISTING bulk-avgift booking, every
generated record flips to betald with zero mark-paid calls, and betald_kr equals
the booked month total.

Pre-freeze fix pass (MC 13495) applied to this file:
* bulk-avgift body pinned to the EXISTING contract (spec amendment A-1,
  app/r_tx.py BulkIn): {"manad": "YYYY-MM", "pris_per_m2": >0} — the previous
  {"month": …} guess false-REDs a correct implementation (P1 screen row).
* filter coverage extended (screen P3 row): the byte-snapshot now also covers
  ar=2025 and a kategori filter, so a side-effect leaking into one uncovered
  filter combination cannot stay green.
* the booked-total scan uses the spec-pinned `ar=2026` filter and the tolerant
  response extraction (amendment A-3 pins the dict-with-items shape and the row
  columns; the list is unpaginated).
* RECORDED DEVIATION (screen contract-gap row): the snapshot uses
  /api/redovisning/2024 + /2023 — seeded bokslut years — deliberately INSTEAD
  of acceptance #7's example /api/redovisning/2026 (no seeded bokslut for 2026,
  so the literal example would false-red). Read the seal accordingly.
* byte-comparison posture (whole response text, not just sum_inflow) is
  faithful to the spec's own "byte-identical to before" wording (screen P4
  row, kept); residual non-determinism risk is to be checked against the
  reference run and noted on the seal.
"""
from urllib.parse import urlencode

# (path, params) rows — names pinned from the clone: `ar` / `kategori` filters
# (app/r_tx.py list_tx, amendment A-3); 2023/2024 = seeded bokslut years
# (db.py seed), 2025 = last seeded transactions year (spec §Data).
_SNAPSHOT = (
    ("/api/transactions", None),
    ("/api/transactions", {"ar": "2026"}),
    ("/api/transactions", {"ar": "2025"}),
    ("/api/transactions", {"ar": "2024", "kategori": "avgift"}),
    ("/api/redovisning/2024", None),
    ("/api/redovisning/2023", None),
)


def _tx_rows(data):
    """Tolerant item extraction (same posture as conftest.seed_units and
    test_fr5_status); amendment A-3 pins the dict-with-items shape + `id` key."""
    return data["items"] if isinstance(data, dict) and "items" in data else data


def _income_snapshot(api):
    """Byte-comparable income state via the endpoints the spec pins: raw
    response text of the transaction list (unfiltered + ar/manad-scope filters
    + a kategori filter) and the yearly redovisning for the seeded bokslut years."""
    snaps = {}
    for path, params in _SNAPSHOT:
        r = api.get(path, params=params)
        key = path + ("?" + urlencode(params) if params else "")
        assert r.status_code == 200, (key, r.status_code, r.text[:300])
        snaps[key] = r.text
    return snaps


def _sum_inflow(api, path="/api/transactions"):
    r = api.get(path)
    assert r.status_code == 200, r.text
    data = r.json()
    assert "sum_inflow" in data, list(data.keys())
    return data["sum_inflow"]


def test_fr8_generate_and_mark_paid_never_change_income(fees, api, seed_units):
    """Covers FR-8: generate for several months plus multiple mark-paid calls
    change the follow-up layer only — transactions and redovisning totals are
    byte-identical before and after (and sum_inflow is unchanged)."""
    before = _income_snapshot(api)
    sum_inflow_before = _sum_inflow(api)

    assert fees.generate("2026-01").status_code == 201
    assert fees.generate("2026-02").status_code == 201
    for i in (0, 1, 2, 3):
        r = fees.mark_paid(seed_units[i]["id"], "2026-01")
        assert r.status_code == 200, (i, r.status_code, r.text)

    after = _income_snapshot(api)
    assert after == before, "income totals changed after generate/mark-paid (double count)"
    assert _sum_inflow(api) == sum_inflow_before


def test_fr8_bulk_avgift_marks_all_betald_without_mark_paid(fees, api, seed_units):
    """Covers FR-8 corollary / acceptance#7: after the EXISTING bulk-avgift booking
    for a generated month, every item is betald with zero mark-paid calls and
    betald_kr equals the booked month total."""
    assert fees.generate("2026-01").status_code == 201

    # EXISTING endpoint, exact pinned shape (amendment A-1; the builder is
    # forbidden from touching this endpoint — Non-goals): BulkIn =
    # {"manad": "YYYY-MM" regex, "pris_per_m2": >0}, success 201 {"created": n}.
    booked = api.post("/api/transactions/bulk-avgift",
                      json={"manad": "2026-01", "pris_per_m2": 43.0})
    assert booked.status_code in (200, 201), (booked.status_code, booked.text)

    resp = fees.expected("2026-01", as_of="2026-01-27")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    statuses = {it["status"] for it in data["items"]}
    assert statuses == {"betald"}, statuses

    booked_rows = _tx_rows(api.get("/api/transactions",
                                   params={"ar": "2026"}).json())
    booked_total = sum(
        tx["belopp"] for tx in booked_rows
        if tx.get("riktning") == "inflow" and tx.get("kategori") == "avgift"
        and str(tx.get("datum", "")).startswith("2026-01")
    )
    assert round(data["totals"]["betald_kr"], 2) == round(booked_total, 2), (
        data["totals"]["betald_kr"], booked_total)
    assert round(data["totals"]["betald_kr"], 2) == round(data["totals"]["forvantat_kr"], 2)
