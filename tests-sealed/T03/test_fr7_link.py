"""T03 sealed acceptance — FR-7 POST /api/reconciliation/link: the manual-link
journey and every pinned status code / Swedish message. Live HTTP only."""


def test_fr7_manual_link_happy_path(api):
    """Covers FR-7. Acceptance item 7: book 2026-01 via bulk-avgift, import a
    1000.00 tokenless deposit, POST link for 1/2 -> 201 with kalla "manuell";
    GET 2026-01 shows 1/2 matchad — the board's judgment outranks the amount."""
    tid, uid = api.booked_2026_01_deposit_and_unit()
    r = api.link(tid, uid, "2026-01")
    assert r.status_code == 201, "manual link must 201, got %s %s" % (r.status_code, r.text[:200])
    j = r.json()
    assert j.get("ok") is True, "FR-7 success body pins ok:true, got %r" % (j,)
    lank = j["lank"]
    assert lank["transaktion_id"] == tid
    assert lank["unit_id"] == uid
    assert lank["manad"] == "2026-01"
    assert lank["kalla"] == "manuell"
    row = api.unit_row("2026-01", "1/2")
    assert row["status"] == "matchad", (
        "manual link must flip the row to matchad whatever the amount: %r" % (row,))
    assert row["kalla"] == "manuell"
    assert row["inbetalt_belopp"] == 1000.0 or abs(row["inbetalt_belopp"] - 1000.0) < 0.01
    assert api.obundna_ids("2026-01") == []
    # MC 13495 FG row: matchad_summa_kr is "sum of linked deposit amounts"
    # (FR-3). This case is the discriminator: linked deposit 1000.00 against
    # unit 1/2's booked 50 m² × 43 kr/m² = 2150.00 — an implementation that
    # sums forvantad_belopp of matched rows instead of the deposits' belopp
    # lands 2150.0 here, and the field is asserted nowhere else non-zero.
    s = api.recon_ok("2026-01")["sammanfattning"]
    assert abs(s["matchad_summa_kr"] - 1000.0) <= 0.01, (
        "FR-3 pins matchad_summa_kr as the sum of LINKED DEPOSIT AMOUNTS "
        "(1000.00 linked, booked expected was 2150.00): %r" % (s,))


def test_fr7_repeat_link_409_already_lankad(api):
    """Covers FR-7. E3 first half: re-linking an already-linked deposit -> 409
    "transaktionen är redan länkad"."""
    tid, uid = api.booked_2026_01_deposit_and_unit()
    assert api.link(tid, uid, "2026-01").status_code == 201
    r = api.link(tid, uid, "2026-01")
    assert r.status_code == 409, "repeat link must 409, got %s" % r.status_code
    assert "transaktionen är redan länkad" in r.text, (
        "FR-7 pins the Swedish 409 message")


def test_fr7_unknown_transaction_404(api):
    """Covers FR-7. Unknown transaktion_id -> 404 "transaktionen finns inte"."""
    _tid, uid = api.booked_2026_01_deposit_and_unit()
    r = api.link(9999999, uid, "2026-01")
    assert r.status_code == 404, "unknown transaction must 404, got %s" % r.status_code
    assert "transaktionen finns inte" in r.text


def test_fr7_unknown_unit_404(api):
    """Covers FR-7. Unknown unit_id -> 404 "enheten finns inte"."""
    tid, _uid = api.booked_2026_01_deposit_and_unit()
    r = api.link(tid, 9999999, "2026-01")
    assert r.status_code == 404, "unknown unit must 404, got %s" % r.status_code
    assert "enheten finns inte" in r.text


def test_fr7_malformed_manad_422(api):
    """Covers FR-7. Malformed manad "2024-13" -> 422
    "manad måste vara YYYY-MM"."""
    tid, uid = api.booked_2026_01_deposit_and_unit()
    r = api.link(tid, uid, "2024-13")
    assert r.status_code == 422, "malformed manad must 422, got %s" % r.status_code
    assert "manad måste vara YYYY-MM" in r.text


def test_fr7_linking_a_booked_fee_422(api):
    """Covers FR-7. The transaction is not a deposit (here: the booked fee row
    itself, unit set) -> 422 "endast inbetalningar utan kopplad lägenhet kan
    länkas"."""
    tid, uid = api.booked_2026_01_deposit_and_unit()
    fee = None
    for row in api.transactions():
        if (str(row.get("datum", "")).startswith("2026-01")
                and row.get("unit_id") == uid
                and row.get("kategori") == "avgift"):
            fee = row
            break
    assert fee is not None, "the bulk-avgift booking must have created a fee row"
    assert fee["id"] != tid
    r = api.link(fee["id"], uid, "2026-01")
    assert r.status_code == 422, (
        "linking a booked fee (not a deposit) must 422, got %s %s"
        % (r.status_code, r.text[:200]))
    assert "endast inbetalningar utan kopplad lägenhet kan länkas" in r.text


def test_fr7_link_before_booking_422(api):
    """Covers FR-7 / Q7: link for a month whose fee is not booked (2027-01) ->
    422 "ingen avgift är bokförd för enheten den månaden"."""
    api.upload_ok("2027-01-15,1000.00,inflow,avgift,Infall,,BG-8")
    dep = api.single_obundna("2027-01")
    unit = api.unit_row("2027-01", "1/2")
    assert unit["forvantad_belopp"] is None
    r = api.link(dep["id"], unit["unit_id"], "2027-01")
    assert r.status_code == 422, (
        "no booked fee for the unit+month must 422, got %s %s"
        % (r.status_code, r.text[:200]))
    assert "ingen avgift är bokförd för enheten den månaden" in r.text
