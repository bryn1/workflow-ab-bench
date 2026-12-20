"""FR-7 / E3 / E6 — manual mark-paid contract.

200 shape, a second call 409, an already-paid-by-the-books record also 409
(never silent idempotence), 404 for unknown unit / un-generated month, and 422
for malformed month or non-integer unit_id."""


def _book_avgift(api, unit_id, month, areal=50.0):
    """Create the books-side avgift inflow that makes a record betald via FR-5
    rule 2 (so a later mark-paid must 409 as already-paid). Body shape pinned
    by spec amendment A-2 (app/r_tx.py TxIn), shared posture with
    test_fr5_status._book_avgift; (200, 201) tolerance kept per the screen."""
    resp = api.post("/api/transactions", json={
        "unit_id": unit_id,
        "belopp": round(areal * 43.0, 2),
        "datum": f"{month}-15",
        "beskrivning": "Avgift test inflow",
        "kategori": "avgift",
        "riktning": "inflow",
    })
    assert resp.status_code in (200, 201), (resp.status_code, resp.text)


def test_fr7_mark_paid_200_shape(fees, api, seed_units):
    """Covers FR-7: marking an unpaid expected record returns 200 with exactly
    {unit_id, month, status:"betald"} and the read model then reports betald."""
    assert fees.generate("2026-01").status_code == 201
    uid = seed_units[0]["id"]

    resp = fees.mark_paid(uid, "2026-01")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body == {"unit_id": uid, "month": "2026-01", "status": "betald"}, body

    got = api.get("/api/fees/expected", params={"month": "2026-01", "as_of": "2026-01-10"}).json()
    row = next(it for it in got["items"] if it["unit_id"] == uid)
    assert row["status"] == "betald"


def test_fr7_mark_paid_twice_is_409(fees, seed_units):
    """Covers FR-7 / E3: marking an already manually-paid record again is a 409,
    never a silent idempotent success."""
    assert fees.generate("2026-01").status_code == 201
    uid = seed_units[1]["id"]
    assert fees.mark_paid(uid, "2026-01").status_code == 200

    second = fees.mark_paid(uid, "2026-01")
    assert second.status_code == 409, (second.status_code, second.text)


def test_fr7_mark_paid_auto_paid_by_books_is_409(fees, api, seed_units):
    """Covers FR-7 / E3: a record already betald through the books (FR-5 rule 2)
    can also never be marked again — 409, same guard as a manual mark."""
    assert fees.generate("2026-01").status_code == 201
    unit = seed_units[2]
    _book_avgift(api, unit["id"], "2026-01", areal=unit["areal_m2"])

    resp = fees.mark_paid(unit["id"], "2026-01")
    assert resp.status_code == 409, (resp.status_code, resp.text)


def test_fr7_mark_paid_unknown_unit_404(fees, seed_units):
    """Covers FR-7: an integer unit_id that is not a registered unit (so no
    expected record for the generated month) is a 404."""
    assert fees.generate("2026-01").status_code == 201
    known = {u["id"] for u in seed_units}
    unknown = max(known) + 9999
    resp = fees.mark_paid(unknown, "2026-01")
    assert resp.status_code == 404, (resp.status_code, resp.text)


def test_fr7_mark_paid_ungenerated_month_404(fees, seed_units):
    """Covers FR-7: marking a valid in-scope month that was never generated is a
    404 (no expected record to pay)."""
    uid = seed_units[0]["id"]
    resp = fees.mark_paid(uid, "2026-05")
    assert resp.status_code == 404, (resp.status_code, resp.text)


def test_fr7_mark_paid_malformed_month_422(fees, seed_units):
    """Covers FR-7 / E6: a malformed month in the mark-paid path is a 422."""
    assert fees.generate("2026-01").status_code == 201
    uid = seed_units[0]["id"]
    for bad in ("2026-13", "202601", "abc"):
        resp = fees.mark_paid(uid, bad)
        assert resp.status_code == 422, (bad, resp.status_code, resp.text)


def test_fr7_mark_paid_non_integer_unit_id_422(fees, seed_units):
    """Covers FR-7 / E6: a non-integer unit_id in the mark-paid path is a 422,
    distinct from the 404 reserved for a well-formed but unknown unit."""
    assert fees.generate("2026-01").status_code == 201
    resp = fees.mark_paid("abc", "2026-01")
    assert resp.status_code == 422, (resp.status_code, resp.text)
