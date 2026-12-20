"""FR-2 / FR-3 — POST /api/arenden: create contract, enum + ISO validation,
write-time by-name reference checks with byte-exact Swedish 404 bodies.

All expectations from spec.md FR-2/FR-3 + acceptance rows 2–5 + clarifications
Q1/Q2. Error bodies are asserted as WHOLE JSON bodies where the spec pins a
`{"detail": ...}` string (byte-exact Swedish), and as 422 + detail-LIST with
the byte-pinned validator msg where the spec pins the pydantic lane.
"""
import datetime

from conftest import ARENDE_KEYS, _msg_pinned

# Spec §Data and seed hooks: valid roster values; seeded 10 members Anna
# Lindqvist … Nils Larsson, 36 units 1/1 … 6/6.
FD_MSG = "forefallodatum måste vara ett giltigt ISO-datum (YYYY-MM-DD)"


def test_fr2_minimal_create_201_defaults(arenden):
    """Covers FR-2 / acceptance #2: minimal body -> 201; status "öppen",
    prioritet "normal"; beskrivning/ansvarig/enhet/forefallodatum null;
    "transitions": [] (detail shape, FR-6 + Q3); exactly the nine column keys
    + transitions (FR-1 SELECT * passthrough)."""
    r = arenden.create({"rubrik": "Packat i tvättstuga", "typ": "fel"})
    assert r.status_code == 201, (r.status_code, r.text[:400])
    row = r.json()
    assert set(row.keys()) == ARENDE_KEYS | {"transitions"}, row.keys()
    assert row["status"] == "öppen"
    assert row["prioritet"] == "normal"
    assert row["beskrivning"] is None and row["ansvarig"] is None
    assert row["enhet"] is None and row["forefallodatum"] is None
    assert row["transitions"] == []  # Q3: empty list, never null/missing
    assert row["rubrik"] == "Packat i tvättstuga" and row["typ"] == "fel"
    assert isinstance(row["id"], int)


def test_fr2_full_create_verbatim(arenden):
    """Covers FR-2/FR-3 / acceptance #3 + FR-9 example body: every field
    stored verbatim, transitions []; the GET detail echoes the same nine
    values (collection-row and detail row are the same SELECT * passthrough)."""
    body = {"rubrik": "Fukt i trapphus 2", "typ": "fel", "beskrivning": "källare",
            "enhet": "2/3", "ansvarig": "Erik Nilsson", "prioritet": "hög",
            "forefallodatum": "2026-02-10"}
    r = arenden.create(body)
    assert r.status_code == 201, (r.status_code, r.text[:400])
    row = r.json()
    assert row["transitions"] == [] and row["status"] == "öppen"
    for k, v in body.items():
        assert row[k] == v, (k, row[k], v)
    d = arenden.detail(row["id"])
    assert d.status_code == 200
    dd = d.json()
    assert {k: dd[k] for k in ARENDE_KEYS} == {k: dd[k] for k in ARENDE_KEYS} and \
           all(dd[k] == v for k, v in body.items()), dd
    assert dd["transitions"] == []


def test_fr2_status_key_and_unknown_keys_ignored(arenden):
    """Covers FR-2 (ignored-input row): a `status` key — or ANY unknown key —
    in the create body is ignored; a new ärende is ALWAYS status "öppen"."""
    r = arenden.create({"rubrik": "Ignorera skräpnycklar", "typ": "anmälning",
                        "status": "avslutad", "transitions": [{"x": 1}],
                        "helt_fremmande": True})
    assert r.status_code == 201, (r.status_code, r.text[:400])
    row = r.json()
    assert row["status"] == "öppen"
    assert row["transitions"] == []
    assert "helt_fremmande" not in row


def test_fr2_shape_violations_all_422(arenden):
    """Covers FR-2 / acceptance #5 (shape legs): missing rubrik/typ, rubrik
    "", typ/prioritet outside their enum -> each 422 with the pydantic default
    {"detail": [...]} LIST (no custom Swedish body — that lane is only the
    validator below)."""
    cases = [
        {"typ": "fel"},                                     # rubrik saknas
        {"rubrik": "ok"},                                   # typ saknas
        {"rubrik": "", "typ": "fel"},                       # rubrik tom sträng
        {"rubrik": "x", "typ": "klander"},                  # typ utanför enum
        {"rubrik": "x", "typ": "fel", "prioritet": "kritisk"},  # prio utanför
    ]
    for body in cases:
        r = arenden.create(body)
        assert r.status_code == 422, (body, r.status_code, r.text[:300])
        detail = r.json()["detail"]
        assert isinstance(detail, list), (body, detail)


def test_fr2_forefallodatum_validator_msg_byte_pinned(arenden):
    """Covers FR-2 / acceptance #5 date leg: a malformed forefallodatum
    answers 422 whose detail msg is byte-pinned to
    "forefallodatum måste vara ett giltigt ISO-datum (YYYY-MM-DD)"
    (r_tx.py datum wording; the strictness mirrors r_tx.is_valid_iso_date:
    shape AND real calendar date)."""
    for bad in ("2026-13-45", "2026-02-30", "20260210", "10-02-2026", "2026-02"):
        r = arenden.create({"rubrik": "datumleg", "typ": "fel", "forefallodatum": bad})
        assert r.status_code == 422, (bad, r.status_code, r.text[:300])
        assert _msg_pinned(r, FD_MSG), (bad, r.text[:400])
    # boundary sanity: a real date passes the validator (2026-02-10 exists).
    ok = arenden.create({"rubrik": "datumleg ok", "typ": "fel",
                         "forefallodatum": "2026-02-10"})
    assert ok.status_code == 201, ok.text[:300]


def test_fr3_ansvarig_unknown_member_404(arenden):
    """Covers FR-2/FR-3 / acceptance #4 first two legs: ansvarig naming no
    member -> 404 "medlem <ansvarig> finns inte" with the submitted value
    echoed after .strip(), byte-exact (Q2's r_import.py by-name contract:
    stripped, EXACT and case-sensitive)."""
    r = arenden.create({"rubrik": "x", "typ": "fel", "ansvarig": "Anna Flyttad"})
    assert r.status_code == 404, (r.status_code, r.text[:300])
    assert r.json() == {"detail": "medlem Anna Flyttad finns inte"}
    # .strip()ed echo: padding is trimmed before both the check and the echo.
    r2 = arenden.create({"rubrik": "x", "typ": "fel", "ansvarig": "  Anna Flyttad  "})
    assert r2.status_code == 404, (r2.status_code, r2.text[:300])
    assert r2.json() == {"detail": "medlem Anna Flyttad finns inte"}
    # case-sensitive exact match (FR-3/Q2): "anna lindqvist" is NOT a member.
    r3 = arenden.create({"rubrik": "x", "typ": "fel", "ansvarig": "anna lindqvist"})
    assert r3.status_code == 404, (r3.status_code, r3.text[:300])
    assert r3.json() == {"detail": "medlem anna lindqvist finns inte"}
    # Check-order pin (FR-2 table / acceptance #4 last leg): BOTH unknown ->
    # the ansvarig 404 wins.
    r4 = arenden.create({"rubrik": "x", "typ": "fel",
                         "ansvarig": "Anna Flyttad", "enhet": "9/9"})
    assert r4.status_code == 404, (r4.status_code, r4.text[:300])
    assert r4.json() == {"detail": "medlem Anna Flyttad finns inte"}, (
        "FR-2 pins the check order: ansvarig is checked FIRST")


def test_fr3_enhet_unknown_unit_404(arenden):
    """Covers FR-2/FR-3 / acceptance #4 third leg: enhet matching no unit ->
    404 "enhet 9/9 finns inte" — the byte-exact existing r_import.py row-skip
    string (checked SECOND, after ansvarig)."""
    r = arenden.create({"rubrik": "x", "typ": "fel", "enhet": "9/9"})
    assert r.status_code == 404, (r.status_code, r.text[:300])
    assert r.json() == {"detail": "enhet 9/9 finns inte"}
    # A valid unit name (seed 1/1 … 6/6) passes — the check is membership, not
    # shape.
    ok = arenden.create({"rubrik": "x", "typ": "fel", "enhet": "6/6"})
    assert ok.status_code == 201, ok.text[:300]
    assert ok.json()["enhet"] == "6/6"


def test_fr3_reference_strings_frozen_at_write_time(arenden, mk, api):
    """Covers FR-3 + clarifications Q2 (write-time freeze): the stored value
    is the stripped string, GET returns it verbatim, and a LATER member
    rename never rewrites the ärende (the string is a frozen reference, never
    a live FK)."""
    m = api.post("/api/members", json={"fornamn": "Frosten", "efternamn": "Referens",
                                       "telefon": None, "epost": None,
                                       "inflyttad_date": "2020-01-01"})
    assert m.status_code == 201, (m.status_code, m.text[:300])
    mid = m.json()["id"]
    row = mk(rubrik="Fryst referens", typ="önskemål", ansvarig=" Frosten Referens ")
    assert row["ansvarig"] == "Frosten Referens"  # stripped, stored verbatim
    # Rename the member AFTER the write (existing PUT contract).
    u = api.put(f"/api/members/{mid}", json={"fornamn": "Twice", "efternamn": "Named",
                                            "telefon": None, "epost": None,
                                            "inflyttad_date": "2020-01-01"})
    assert u.status_code == 200, (u.status_code, u.text[:300])
    d = arenden.detail(row["id"])
    assert d.status_code == 200
    assert d.json()["ansvarig"] == "Frosten Referens", (
        "Q2: the frozen string must survive a member rename unchanged")


def test_fr2_typ_and_prioritet_enums_byte_exact_roundtrip(arenden):
    """Covers FR-2 enum legs + E9/Q1 (identical-field duplicates): all three
    typ words and all three prioritet words are accepted and stored byte-exact
    (å/ä/ö pinned byte-exact); creating TWICE with identical field values
    answers 201 twice with DISTINCT ids (identity is the id — nothing else is
    unique) and BOTH are listed."""
    for typ in ("fel", "anmälning", "önskemål"):
        for prio in ("låg", "normal", "hög"):
            r = arenden.create({"rubrik": f"enum {typ} {prio}", "typ": typ,
                                "prioritet": prio})
            assert r.status_code == 201, (typ, prio, r.status_code, r.text[:300])
            assert r.json()["typ"] == typ and r.json()["prioritet"] == prio
    # E9 acceptance #12: byte-identical bodies -> two rows, distinct ids.
    body = {"rubrik": "Två boende samma läcka", "typ": "fel", "beskrivning": "docker",
            "enhet": "1/1", "ansvarig": "Anna Lindqvist", "prioritet": "hög",
            "forefallodatum": "2026-04-01"}
    r1 = arenden.create(body)
    r2 = arenden.create(body)
    assert r1.status_code == 201 and r2.status_code == 201, (r1.text[:200], r2.text[:200])
    id1, id2 = r1.json()["id"], r2.json()["id"]
    assert id1 != id2, "E9: identity is the id — silently swallowing the second report loses data"
    listed = [i["id"] for i in arenden.list().json()["items"]]
    assert id1 in listed and id2 in listed, "both duplicates listed"
