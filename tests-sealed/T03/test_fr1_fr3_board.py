"""T03 sealed acceptance — FR-1 import entry point, FR-2 read-only expected
income, FR-3 GET /api/reconciliation contract, FR-12 docs. Live HTTP only.

Freeze-level pins applied per the spec's "Amendments (pre-freeze)" (MC 13495):
GET /api/transactions rows carry exactly the columns id, datum, belopp,
riktning, kategori, beskrivning, unit_id, referens (db.py CREATE TABLE
transactions, SELECT * passthrough — VERIFIED at the clone), ordered datum
ASC then id ASC (VERIFIED: r_tx.py list_tx `ORDER BY datum, id`); and 26 of
the 36 seeded units (everything outside 1/1–1/6 and 2/1–2/4) have no rights
holder, so their `efternamn` is null."""
import os

from conftest import APP_DIR

import pytest


def test_fr1_import_returns_imported_skipped(api):
    """Covers FR-1. The existing CSV import keeps its exact contract:
    multipart upload, response {imported, skipped}; rows with empty `enhet`
    import with unit_id null and become deposits."""
    j = api.upload_ok(
        '2024-06-05,1280.00,inflow,avgift,"Inbetalning 1/1",,BG-1\n'
        "2024-06-06,999.00,inflow,avgift,Annat,,BG-2\n")
    assert j["imported"] == 2, "two valid deposit rows must import: %r" % (j,)
    assert j["skipped"] == [], "clean CSV must skip nothing: %r" % (j,)  # r_import.py: skipped is a list
    # Both rows are deposits (no unit). "Inbetalning 1/1" may auto-match per
    # FR-4 and leave the unlinked list; the tokenless row must remain there.
    ids = api.obundna_ids("2024-06")
    assert len(ids) >= 1, "tokenless imported avgift inflow must be a deposit"


def test_fr3_seeded_posture(api):
    """Covers FR-3. Acceptance item 1: clean seed, GET ?manad=2024-06 -> 200,
    36 enheter sorted by ascending unit id, every forvantad_belopp set
    (1/1 -> 1280.0), all "ej matchad", obundna empty, antal_matchade 0,
    forvantad_summa_kr 96000.0. Plus the freeze-pinned no-holder row: seeded
    units outside 1/1–1/6 and 2/1–2/4 carry no rights holder, so FR-3's
    "efternamn ... null if none" is exercised on a real seeded unit."""
    j = api.recon_ok("2024-06")
    assert j["manad"] == "2024-06"
    enheter = j["enheter"]
    assert len(enheter) == 36, "seed has 36 units, got %d" % len(enheter)
    ids = [e["unit_id"] for e in enheter]
    assert ids == sorted(ids) and len(set(ids)) == 36, (
        "enheter must be sorted by ascending unit id")
    for e in enheter:
        assert e["status"] == "ej matchad", "seeded month has no deposits: %r" % (e,)
        assert e["transaktion_id"] is None and e["kalla"] is None
        assert e["forvantad_belopp"] is not None, (
            "seeded month must have a booked fee for every unit: %r" % (e,))
    row = api.unit_row("2024-06", "1/1")
    assert row["efternamn"] == "Lindqvist"
    assert row["forvantad_belopp"] == pytest.approx(1280.0, abs=0.01)
    noholder = api.unit_row("2024-06", "6/6")
    assert noholder["efternamn"] is None, (
        "FR-3 pins efternamn null when no rights holder exists; the seed has "
        "no holder for 6/6 (spec amendments): %r" % (noholder,))
    assert j["obundna_transaktioner"] == []
    s = j["sammanfattning"]
    assert s["antal_matchade"] == 0
    assert s["antal_ej_matchade"] == 36
    assert s["matchad_summa_kr"] == pytest.approx(0.0, abs=0.01)
    assert s["forvantad_summa_kr"] == pytest.approx(96000.0, abs=0.5), (
        "spec acceptance item 1 pins 96000.0 for the seeded 2024 month")


def test_fr3_month_full_year_month_422_on_2024_13(api):
    """Covers FR-3. manad must be exactly YYYY-MM; 2024-13 -> 422 (E6)."""
    r = api.recon("2024-13")
    assert r.status_code == 422, "manad=2024-13 must 422, got %s" % r.status_code


def test_fr3_month_bare_number_422(api):
    """Covers FR-3. A bare month number is NOT accepted here (unlike the
    transactions filter): manad=6 -> 422."""
    r = api.recon("6")
    assert r.status_code == 422, "manad=6 must 422, got %s" % r.status_code


def test_fr3_month_missing_422(api):
    """Covers FR-3. manad is REQUIRED: GET without it -> 422."""
    r = api.recon(None)
    assert r.status_code == 422, "missing manad must 422, got %s" % r.status_code


def test_fr3_empty_month_is_state_not_error(api):
    """Covers FR-3. Acceptance item 10 / E6: valid YYYY-MM with no fees and no
    deposits -> 200 with the full 36-unit roster, forvantad_belopp null,
    status "ej matchad", obundna [], totals 0."""
    j = api.recon_ok("2027-02")
    enheter = j["enheter"]
    assert len(enheter) == 36
    for e in enheter:
        assert e["forvantad_belopp"] is None, "no fee booked for 2027-02: %r" % (e,)
        assert e["status"] == "ej matchad"
    assert j["obundna_transaktioner"] == []
    s = j["sammanfattning"]
    assert s["antal_matchade"] == 0 and s["antal_ej_matchade"] == 36
    assert s["forvantad_summa_kr"] == pytest.approx(0.0, abs=0.01)
    assert s["matchad_summa_kr"] == pytest.approx(0.0, abs=0.01)


def test_fr3_obundna_ordered_datum_then_id(api):
    """Covers FR-3. obundna_transaktioner lists every unlinked deposit in
    (datum, id) order. The direction is pinned ASCENDING by the spec
    amendments, VERIFIED from the existing GET /api/transactions (r_tx.py
    list_tx `ORDER BY datum, id`) that the spec's "like" clause points at."""
    api.upload_ok(
        "2024-06-20,500.00,inflow,avgift,godis1,,B1\n"
        "2024-06-10,501.00,inflow,avgift,godis2,,B2\n"
        "2024-06-10,502.00,inflow,avgift,godis3,,B3\n")
    rows = api.recon_ok("2024-06")["obundna_transaktioner"]
    assert len(rows) == 3, "three tokenless deposits must all be unlinked"
    datum = [r["datum"] for r in rows]
    assert datum == ["2024-06-10", "2024-06-10", "2024-06-20"], (
        "obundna must order by datum ascending (pinned in the amendments): %r" % (datum,))
    same_day = [r["id"] for r in rows if r["datum"] == "2024-06-10"]
    assert same_day == sorted(same_day) and len(same_day) == 2, (
        "ties on datum must order by id ascending")


def test_fr2_recon_read_only_no_rebooking(api):
    """Covers FR-2. Expected income is the existing booking, read-only:
    reading reconciliation never books or mutates fees — the booked avgift
    inflow rows for the month are identical before and after two GETs.
    `before` is asserted non-empty so a row-key mismatch (keys pinned in the
    spec amendments) can never make this leg vacuously green (MC 13495)."""
    def booked_rows():
        return sorted(
            (r["id"], r.get("unit_id"), r.get("belopp"))
            for r in api.transactions()
            if str(r.get("datum", "")).startswith("2024-06")
            and r.get("unit_id") is not None)
    before = booked_rows()
    assert before, (
        "harness: the seeded month must show booked fee rows through "
        "GET /api/transactions with the amendment-pinned keys "
        "(datum, unit_id, belopp, id) — an empty filter here would make "
        "this compare vacuously green")
    api.recon_ok("2024-06")
    api.recon_ok("2024-06")
    assert booked_rows() == before, (
        "FR-2: reconciliation introduces no second booking path")


def test_fr12_docs_architecture_pins_new_endpoints():
    """Covers FR-12. docs/ARCHITECTURE.md gains the two new endpoints IN ITS
    PINNED API TABLE (MC 13495 P3: prose pasting must not pass — each
    endpoint must appear on a Markdown table row). The "no other documented
    contract changes" half is diff-level and stays a recorded freeze-level
    gap, not checkable by a sealed black-box leg."""
    path = os.path.join(APP_DIR, "docs", "ARCHITECTURE.md")
    assert os.path.isfile(path), "expected docs/ARCHITECTURE.md in the app repo"
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    table = "\n".join(ln.strip() for ln in text.splitlines()
                      if ln.strip().startswith("|"))
    assert ("/api/reconciliation" in table or "`/reconciliation" in table), (  # doc idiom: existing rows carry no /api prefix
        "FR-12: GET /api/reconciliation must appear on an API-table row "
        "(line starting with '|'), not merely somewhere in the prose")
    assert ("/api/reconciliation/link" in table or "`/reconciliation/link" in table), (  # doc idiom: no /api prefix
        "FR-12: /api/reconciliation/link must appear on an API-table row")
