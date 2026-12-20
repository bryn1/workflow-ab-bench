"""FR-2 / FR-3 / FR-4 — the meeting register: create, read, update.

Covers the fresh-seed empty register (acceptance #1 / E7 / Q6: empty is a
STATE, 200), the create-validation ladder with the byte-pinned Swedish
messages (spec endpoint table), the strict-ISO date legs derived from the
suite's own MIRROR of the §C-3 validator (incl. the pinned 2025-02-29 leg —
2025 is not a leap year), the `(datum, id)` list order (Q11/E10) and the
full-row PUT with its 404.
"""
from conftest import SEED_MEMBER_NAMES, detail, is_valid_iso_date

_MSG_DATUM = "datum måste vara ett giltigt ISO-datum (YYYY-MM-DD)"
_MSG_AMNE = "amne får inte vara tomt"
_MSG_STATUS = "status måste vara planerad eller avholden"
_MSG_404 = "mötet finns inte"


def test_a01_fresh_seed_empty_register(motes):
    """Covers acceptance #1 / E7 / Q6. The seed ships the register EMPTY: the
    list is a 200 {"items": []}, the overblivna query is a 200 with an empty
    punkter array echoing the requested as_of, and a nonexistent meeting row
    404s with the exact detail — the ONLY 404 in this trio."""
    lst = motes.list_motes()
    assert lst.status_code == 200, lst.text
    assert lst.json() == {"items": []}, lst.text

    ov = motes.overblivna(as_of="2026-06-01")
    assert ov.status_code == 200, ov.text
    assert ov.json() == {"as_of": "2026-06-01", "punkter": []}, ov.text

    missing = motes.get_mote(1)
    assert missing.status_code == 404, missing.text
    assert detail(missing) == _MSG_404, missing.text


def test_a02_create_defaults_planerad(motes):
    """Covers FR-2 / worked example 1. A body without `status` defaults to
    `planerad` and 201s the FULL row {id, datum, amne, status}; the row reads
    back through GET /api/motes/{id}."""
    resp = motes.create_mote("2026-02-10", "Extra stämma")
    assert resp.status_code == 201, resp.text
    row = resp.json()
    assert set(row) == {"id", "datum", "amne", "status"}, row
    assert row["datum"] == "2026-02-10" and row["amne"] == "Extra stämma"
    assert row["status"] == "planerad", row
    assert isinstance(row["id"], int)

    got = motes.get_mote(row["id"])
    assert got.status_code == 200, got.text
    assert got.json() == row, got.text


def test_a03_create_validation_ladder(motes):
    """Covers FR-2 / §C-3 / Q4 / acceptance #3 as ONE ladder (first failure
    answers, byte-pinned messages). DATUM: every value the suite's own mirror
    of the §C-3 strict validator rejects 422s the datum message — including
    the pinned 2025-02-29 (2025 is NOT a leap year) and 2026-02-30 — while the
    mirror-accepted leap date 2024-02-29 creates fine (positive control, no
    vacuous green). AMNE: "" and whitespace-only 422 the amne message; the
    stored value is the TRIMMED string. STATUS: outside the enum 422s the
    status message; an explicit "avholden" is stored as given. A wrong-TYPE
    field answers the automatic 422 (STATUS pinned only, §C-2/Q10)."""
    invalid = ["20260210", "2026-2-10", "2025-02-29", "2026-02-30", "", "abc",
               "2026-02-10T00:00"]
    for bad in invalid:
        assert not is_valid_iso_date(bad), f"mirror says {bad!r} valid?"
        resp = motes.create_mote(bad, "Datumtest")
        assert resp.status_code == 422, (bad, resp.status_code, resp.text)
        assert detail(resp) == _MSG_DATUM, (bad, resp.text)

    assert is_valid_iso_date("2024-02-29")  # mirror positive control
    ok = motes.create_mote("2024-02-29", "Skottdagsmöte")
    assert ok.status_code == 201, ok.text
    assert ok.json()["datum"] == "2024-02-29"

    for blank in ("", "   "):
        resp = motes.create_mote("2026-05-01", blank)
        assert resp.status_code == 422, (blank, resp.status_code, resp.text)
        assert detail(resp) == _MSG_AMNE, (blank, resp.text)

    trimmed = motes.create_mote("2026-05-01", "  Extra stämma  ")
    assert trimmed.status_code == 201, trimmed.text
    assert trimmed.json()["amne"] == "Extra stämma", trimmed.text

    bad_status = motes.create_mote("2026-05-01", "Möte", status="inställt")
    assert bad_status.status_code == 422, bad_status.text
    assert detail(bad_status) == _MSG_STATUS, bad_status.text

    avholden = motes.create_mote("2026-05-01", "Möte", status="avholden")
    assert avholden.status_code == 201, avholden.text
    assert avholden.json()["status"] == "avholden"

    wrong_type = motes.api.post("/api/motes",
                                json={"datum": 5, "amne": "Typfall"})
    assert wrong_type.status_code == 422, wrong_type.text  # automatic shape


def test_a04_order_datum_then_id_same_day_legal(motes):
    """Covers FR-3 / Q11 / E10 / acceptance #3. Meetings sort by `(datum, id)`
    ASCENDING regardless of insertion order: the third meeting is inserted
    OUT OF ORDER (same datum as the first) to prove datum sorts before id,
    and two meetings on the SAME datum are both legal (no unique constraint)."""
    b = motes.create_mote("2026-03-05", "B mars").json()
    a = motes.create_mote("2026-02-10", "A februari").json()
    c = motes.create_mote("2026-02-10", "C samma datum").json()  # E10 dup datum

    items = motes.list_motes().json()["items"]
    assert [it["id"] for it in items] == [a["id"], c["id"], b["id"]], items
    assert [it["datum"] for it in items] == ["2026-02-10", "2026-02-10",
                                             "2026-03-05"]
    # total order: ids ascending within the tied datum (Q11). Screen NOTE-4
    # repair: the old `a<c<b or a<c` tail was a tautology after the exact
    # order pin above (the second branch can never fail when the first
    # does) — dropped to the single meaningful pin.
    assert a["id"] < c["id"], (a, c)


def test_a05_put_full_row_and_unknown_404(motes):
    """Covers FR-4. PUT is a full-row replace returning the updated row;
    validation and messages are FR-2's (same ladder); an unknown id 404s with
    the exact detail before anything else matters."""
    created = motes.create_mote("2026-02-10", "Extra stämma").json()

    upd = motes.put_mote(created["id"], "2026-02-11", "Extra stämma II",
                        "avholden")
    assert upd.status_code == 200, upd.text
    assert upd.json() == {"id": created["id"], "datum": "2026-02-11",
                         "amne": "Extra stämma II", "status": "avholden"}

    bad = motes.put_mote(created["id"], "2026-13-01", "X", "planerad")
    assert bad.status_code == 422, bad.text
    assert detail(bad) == _MSG_DATUM, bad.text

    missing = motes.put_mote(999999, "2026-02-11", "Y", "planerad")
    assert missing.status_code == 404, missing.text
    assert detail(missing) == _MSG_404, missing.text


def test_a06_create_validation_order_first_failure(motes):
    """Covers FR-2's "Validation, in this order (first failure answers)"
    with COMBINED-invalid requests (screen FIX-3): the single-field ladder
    in a03 cannot distinguish a swapped check order. datum BEFORE amne: an
    invalid datum together with an empty amne answers the datum message;
    datum BEFORE status: invalid datum + out-of-enum status still answers
    the datum message; amne BEFORE status: empty amne + bad status answers
    the amne message. Spec-pinned verbatim by FR-2's order sentence."""
    datum_before_amne = motes.create_mote("2026-02-30", "")
    assert datum_before_amne.status_code == 422, datum_before_amne.text
    assert detail(datum_before_amne) == _MSG_DATUM, datum_before_amne.text

    datum_before_status = motes.create_mote("2026-13-01", "Datum först",
                                            status="inställt")
    assert datum_before_status.status_code == 422, datum_before_status.text
    assert detail(datum_before_status) == _MSG_DATUM, datum_before_status.text

    amne_before_status = motes.create_mote("2026-05-01", "   ",
                                           status="inställt")
    assert amne_before_status.status_code == 422, amne_before_status.text
    assert detail(amne_before_status) == _MSG_AMNE, amne_before_status.text


def test_a07_noninteger_path_ids_automatic_422(api):
    """Covers E8 + the endpoint table's tail row (screen FIX-5): "Non-integer
    path ids … produce FastAPI's automatic 422 (list detail, §C-2); STATUS
    pinned only". Representative garbage-id requests across the int-param
    families: the meeting row route, the punkt collection route and the
    beslut route. Every body carries VALID fields so the path id is the only
    possible cause of the 422 — an implementation answering the business 404
    (or a 500) for path garbage fails here. No detail assertion: the
    automatic list shape is deliberately not pinned beyond STATUS."""
    resp = api.get("/api/motes/abc")
    assert resp.status_code == 422, ("mote row", resp.status_code,
                                      resp.text[:200])

    resp = api.post("/api/motes/abc/punkter", json={"rubrik": "Hyfsad rubrik"})
    assert resp.status_code == 422, ("punkt create", resp.status_code,
                                      resp.text[:200])

    resp = api.post("/api/motes/1/punkter/abc/beslut",
                    json={"beslut": "godkänd"})
    assert resp.status_code == 422, ("beslut", resp.status_code,
                                      resp.text[:200])
