"""POST /api/lån: the byte-exact lån object with pinned +28-day date math,
exemplar consumption/exhaustion (FR-14), the PINNED check order of FR-13
(shape/date 400 → bok 404 → medlem 404 → cap 409 → copies 409) exercised
through its double-violation combos — including existence-404 BEFORE
business-409 (global pinned table) — and the member cap ladder of A-7.
Covers FR-12, FR-13, FR-14, A-3, A-4, A-7, A-10, E7, Q1, Q5."""

from conftest import ERR_BOK_404, ERR_CAP, ERR_CAP_UTF8, ERR_COPIES, ERR_MEDLEM_404

# Byte-exact A-3 lån literal with the Swedish key bytes pinned explicitly
# (å = C3 A5, ö = C3 B6, ä = C3 A4) and a str-parity self-check so the
# escaped form provably equals the NFC literal encoded as UTF-8.
EXACT_LAN_1 = (b'{"id": 1, "bok_id": 1, "medlem_id": 1, '
               b'"utl\xc3\xa5nad_datum": "2027-12-28", "f\xc3\xb6rfallodatum": "2028-01-25", '
               b'"status": "aktiv", "\xc3\xa5terl\xc3\xa4mnad_datum": null}')
assert EXACT_LAN_1 == (
    '{"id": 1, "bok_id": 1, "medlem_id": 1, '
    '"utlånad_datum": "2027-12-28", "förfallodatum": "2028-01-25", '
    '"status": "aktiv", "återlämnad_datum": null}').encode("utf-8"), \
    "suite self-check: EXACT_LAN_1 bytes must be the NFC UTF-8 form of the pinned literal"


def test_a3_lan_201_byte_exact_and_28_day_math(srv):
    """Covers FR-12, A-3, E7, Q1 — POST /api/lån {"bok_id":1,"medlem_id":1,
    "utlånad_datum":"2027-12-28"} answers 201 with the byte-exact lån object
    (key order pinned; förfallodatum = utlånad_datum + 28 calendar days =
    "2028-01-25", the pinned year-crossing leg; status "aktiv";
    återlämnad_datum null). A second loan "2028-02-01" lands förfallodatum
    "2028-02-29": the leap day is a legal derived date (E7)."""
    srv.add_bok("Sommarvinter", "978-1-11-111111-1", 3)
    srv.add_medlem("Tora")
    r = srv.lan(1, 1, "2027-12-28")
    assert r.status_code == 201, "A-3: lån POST got {} ({!r})".format(r.status_code, r.text[:200])
    srv.expect_json_ct(r)
    assert r.content == EXACT_LAN_1, \
        "A-3: lån body {!r} != byte-exact literal {!r}".format(r.content, EXACT_LAN_1)
    assert r.json()["förfallodatum"] == "2028-01-25", \
        "FR-12/Q1: 2027-12-28 + 28 dar must be 2028-01-25, got {!r}".format(r.json()["förfallodatum"])

    srv.add_bok("Tand", "t", 1)
    srv.add_medlem("Birger")
    r2 = srv.lan(2, 2, "2028-02-01")
    assert r2.status_code == 201 and r2.json()["förfallodatum"] == "2028-02-29", \
        "E7: 2028-02-01 + 28 dar = 2028-02-29 (leap), got {!r}".format(
            (r2.status_code, r2.text[:160]))


def test_a4_exemplar_consumption_and_exhaustion(srv):
    """Covers FR-14, FR-13(5), A-4 — an active loan consumes one copy: bok 1
    (exemplar 2) reads tillgangliga 2, then 1 after lån 1 (medlem 1), then 0
    after lån 2 (medlem 2); a third loan for the same bok (fresh medlem 3)
    answers 409 {"error": "inga exemplar lediga"} and records nothing; after
    lån 1 is returned the copy is freed (tillgangliga 1) and the same third
    loan now succeeds."""
    srv.add_bok("Två", "e2", 2)
    for namn in ("Maja", "Olof", "Pia"):
        srv.add_medlem(namn)
    assert srv.bok_json(1)["tillgangliga"] == 2, "A-4: fresh bok must read tillgangliga == exemplar"

    l1 = srv.make_lan(1, 1, "2028-01-01")
    assert srv.bok_json(1)["tillgangliga"] == 1, "FR-14: one active loan must consume one copy"
    l2 = srv.make_lan(1, 2, "2028-01-01")
    assert srv.bok_json(1)["tillgangliga"] == 0, "A-4: bok must read tillgangliga 0 when fully out"

    r = srv.lan(1, 3, "2028-01-01")
    err = srv.expect_bytes(r, 409, ERR_COPIES)
    assert err == ERR_COPIES, "A-4: exhaustion copy {!r}".format(err)
    assert [x["id"] for x in srv.lan_list_json()] == [l1["id"], l2["id"]], \
        "FR-13(5): a refused loan records nothing"

    assert srv.returnera(l1["id"], "2028-01-20").status_code == 200, "FR-14: return must succeed"
    assert srv.bok_json(1)["tillgangliga"] == 1, "FR-14: a return frees the copy immediately"
    r = srv.lan(1, 3, "2028-01-01")
    assert r.status_code == 201, \
        "FR-14: after freeing a copy the loan must succeed, got {} ({!r})".format(r.status_code, r.text[:120])


def test_a10_bok_404_before_medlem_404(srv):
    """Covers FR-13(2)(3), A-10, Q5 — existence is checked bok BEFORE medlem:
    unknown bok + unknown medlem answers 404 "boken finns inte"; valid bok +
    unknown medlem answers 404 "medlemmen finns inte"; unknown bok + VALID
    medlem still answers the bok 404. Copies asserted parsed + raw wire."""
    srv.add_bok("En", "e1", 1)
    srv.add_medlem("Tora")
    flips = [
        ({"bok_id": 99, "medlem_id": 99}, ERR_BOK_404),
        ({"bok_id": 1, "medlem_id": 99}, ERR_MEDLEM_404),
        ({"bok_id": 99, "medlem_id": 1}, ERR_BOK_404),
    ]
    for body, pinned in flips:
        r = srv.post("/api/lån", json=dict(body, utlånad_datum="2028-05-01"))
        srv.expect_bytes(r, 404, pinned)
    assert srv.lan_list_json() == [], "FR-13: refused existence legs record nothing"


def test_a7_cap_before_copies_and_history_frees_cap(srv):
    """Covers FR-13(4)(5), A-7, Q5 — the member cap ladder: with tre aktiva
    lån (böcker 2,3,4 → medlem 4) a fourth lån of bok 5 answers 409
    {"error": "max tre lån"} (raw wire b"max tre l\\xc3\\xa5n"), AND the same
    fourth lån aimed at bok 4 — which has 0 lediga exemplar — ALSO answers
    "max tre lån": the cap is checked BEFORE copy availability. After
    returning the bok-3 loan, lån of bok 5 succeeds (201): avslutade loans
    do not count against the cap."""
    srv.add_bok("Ett", "b1", 1)          # bok 1
    for titel in ("Två", "Tre", "Fyra", "Fem"):
        srv.add_bok(titel, "b-" + titel, 1)  # böcker 2..5
    for namn in ("Anna", "Bertil", "Cesar", "Daga"):
        srv.add_medlem(namn)             # medlemmar 1..4

    srv.make_lan(2, 4, "2028-01-02")     # lån 1: bok 2 → Daga
    srv.make_lan(3, 4, "2028-01-03")     # lån 2: bok 3 → Daga
    srv.make_lan(4, 4, "2028-01-04")     # lån 3: bok 4 → Daga

    r = srv.lan(5, 4, "2028-01-05")      # fourth loan, bok 5 (ledig!)
    srv.expect_bytes(r, 409, ERR_CAP, wire=ERR_CAP_UTF8)
    r = srv.lan(4, 4, "2028-01-05")      # double violation: bok 4 has 0 lediga
    srv.expect_bytes(r, 409, ERR_CAP, wire=ERR_CAP_UTF8)
    assert len(srv.lan_list_json()) == 3, "A-7: both refused fourth lån record nothing"

    assert srv.returnera(2, "2028-01-10").status_code == 200
    r = srv.lan(5, 4, "2028-01-05")
    assert r.status_code == 201, \
        "A-7: an avslutad loan must free the cap slot, got {} ({!r})".format(r.status_code, r.text[:120])


def test_fr13_existence_404_before_business_409(srv):
    """Covers FR-13, the global pinned order table (shape 400 → existence
    404 → business 409), Q5, FIX-2 — an existence 404 is decided BEFORE a
    business 409. Setup puts the world in DOUBLE-violation posture: bok 1
    (exemplar 3) fully lent to medlem 1, so medlem 1 IS at the three-active-
    lån cap AND bok 1 reads tillgangliga 0. Then: capped medlem + unknown
    bok answers 404 "boken finns inte" (NOT 409 "max tre lån"); unknown bok
    + unknown medlem answers 404 "boken finns inte" (bok before medlem per
    the table); full bok + unknown medlem answers 404 "medlemmen finns
    inte" (NOT 409 "inga exemplar lediga"). No refusal records a new row."""
    srv.add_bok("Hyllkak", "cap-fix2", 3)
    srv.add_medlem("Daga")
    for dag in ("2028-05-01", "2028-05-02", "2028-05-03"):
        srv.make_lan(1, 1, dag)              # 3 active lån: cap reached AND bok full
    assert srv.bok_json(1)["tillgangliga"] == 0, "FIX-2 setup: bok 1 must read 0 lediga"

    r = srv.lan(99, 1, "2028-05-04")         # bok-404 must beat cap-409
    srv.expect_bytes(r, 404, ERR_BOK_404)
    r = srv.lan(99, 99, "2028-05-04")        # unknown bok + unknown medlem
    srv.expect_bytes(r, 404, ERR_BOK_404)
    r = srv.lan(1, 99, "2028-05-04")         # medlem-404 must beat copies-409
    srv.expect_bytes(r, 404, ERR_MEDLEM_404)
    assert [x["id"] for x in srv.lan_list_json()] == [1, 2, 3], \
        "FIX-2: the existence-before-business refusals must record no new loan row"
