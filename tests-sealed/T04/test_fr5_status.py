"""FR-5 / E4 — status derivation order (betald > betald-in-books > förfallen > saknar).

Status is read-time derived, so a booked avgift inflow (rule 2) flips exactly the
matching unit to `betald`, a manual mark (rule 1) keeps `betald` even after the
underlying transaction is removed, and `förfallen` only appears STRICTLY after the
effective due date (on the due date an unpaid record is still `saknar`).
"""


def _items(api, month, as_of):
    resp = api.get("/api/fees/expected",
                   params={"month": month, "as_of": as_of})
    assert resp.status_code == 200, resp.text
    return {it["unit_id"]: it for it in resp.json()["items"]}


def _status_map(api, month, as_of):
    return {uid: it["status"] for uid, it in _items(api, month, as_of).items()}


def _book_avgift(api, unit_id, month, day="15", rate=43.0, areal=50.0):
    """Insert ONE single avgift inflow exactly as FR-5 rule 2 defines it
    (riktning=inflow, kategori=avgift, matching unit_id, datum inside month M).

    The body carries the full required-field set of the EXISTING endpoint,
    pinned by amendment A-2 (app/r_tx.py TxIn: datum/belopp>0/riktning/
    kategori required; beskrivning/unit_id/referens optional; success 201)."""
    resp = api.post("/api/transactions", json={
        "unit_id": unit_id,
        "belopp": round(areal * rate, 2),
        "datum": f"{month}-{day}",
        "beskrivning": "Avgift test inflow",
        "kategori": "avgift",
        "riktning": "inflow",
    })
    assert resp.status_code in (200, 201), (resp.status_code, resp.text)
    return f"{month}-{day}"


def _avgift_tx_id(api, unit_id, datum):
    """Find the id of the avgift inflow booked for (unit_id, datum).

    Queries the spec-pinned `ar` filter (acceptance #7) instead of the bare
    unfiltered list — dropping the no-pagination assumption the screen flagged
    (P2 false-red row) — then scans the filtered rows. Amendment A-3 (clone
    HEAD 9a9402f: app/r_tx.py list_tx `SELECT *`, app/db.py CREATE TABLE
    transactions) pins the response shape {items, sum_inflow, sum_outflow},
    the unpaginated list, and the row columns incl. the id key `id`."""
    resp = api.get("/api/transactions", params={"ar": datum[:4]})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    rows = data["items"] if isinstance(data, dict) and "items" in data else data
    for tx in rows:
        if (tx.get("unit_id") == unit_id and tx.get("datum") == datum
                and tx.get("riktning") == "inflow"
                and tx.get("kategori") == "avgift"):
            return tx["id"]
    raise AssertionError(f"avgift inflow for unit {unit_id} on {datum} not found")


def test_fr5_förfallen_only_strictly_after_due(fees, api, seed_units):
    """Covers FR-5 / E4: with no payments, an unpaid record is `saknar` before and
    ON the due date (2026-01-26) and becomes `förfallen` only the day AFTER."""
    assert fees.generate("2026-01").status_code == 201
    uid = seed_units[0]["id"]

    before = _status_map(api, "2026-01", "2026-01-25")
    on_due = _status_map(api, "2026-01", "2026-01-26")
    after = _status_map(api, "2026-01", "2026-01-27")

    assert before[uid] == "saknar", before[uid]
    assert on_due[uid] == "saknar", "förfallen must NOT appear on the due date"
    assert after[uid] == "förfallen", after[uid]
    # The transition is uniform across all units (no payments exist).
    assert set(before.values()) == {"saknar"}
    assert set(on_due.values()) == {"saknar"}
    assert set(after.values()) == {"förfallen"}


def test_fr5_booked_avgift_marks_only_that_unit_betald(fees, api, seed_units):
    """Covers FR-5 rule 2: booking one avgift inflow for a single unit makes that
    item `betald` while the others (past due, no inflow) stay `förfallen`."""
    assert fees.generate("2026-01").status_code == 201
    paid_unit = seed_units[0]
    _book_avgift(api, paid_unit["id"], "2026-01", areal=paid_unit["areal_m2"])

    statuses = _status_map(api, "2026-01", "2026-01-27")
    assert statuses[paid_unit["id"]] == "betald"
    others = [s for uid, s in statuses.items() if uid != paid_unit["id"]]
    assert others and set(others) == {"förfallen"}, statuses


def test_fr5_manual_mark_survives_book_reversal(fees, api, seed_units):
    """Covers FR-5 rule 1 over rule 2: a manually marked record stays `betald`
    even after a matching transaction is booked and then deleted — the manual mark
    is the primary status source and persists independently of the books."""
    assert fees.generate("2026-01").status_code == 201
    unit = seed_units[1]

    assert fees.mark_paid(unit["id"], "2026-01").status_code == 200
    # as_of BEFORE the due date: without the manual mark this unit would be saknar.
    before = _status_map(api, "2026-01", "2026-01-10")
    assert before[unit["id"]] == "betald"

    # Book then delete a matching inflow; the manual mark must survive it.
    datum = _book_avgift(api, unit["id"], "2026-01", areal=unit["areal_m2"])
    tx_id = _avgift_tx_id(api, unit["id"], datum)
    dele = api.delete(f"/api/transactions/{tx_id}")
    assert dele.status_code in (200, 204), (dele.status_code, dele.text)

    after = _status_map(api, "2026-01", "2026-01-10")
    assert after[unit["id"]] == "betald", "manual mark (rule 1) must dominate/survive"
