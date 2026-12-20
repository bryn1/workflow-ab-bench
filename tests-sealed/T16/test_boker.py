"""POST/GET on /api/böcker: the byte-exact bok literal, verbatim storage,
the body-violation battery (bool-as-int, float, ≤ 0), legal duplicate ISBNs
and the EB-4 NFD echo leg, and the GET-by-id 404. Covers FR-5, FR-6, FR-7,
FR-8, A-2, E1, E2, E3, E4, Q4, Q8."""

from conftest import ISBN_NFC, ISBN_NFC_UTF8, ISBN_NFD, ISBN_NFD_UTF8, ERR_BOK_404, ERR_UNDERLAG, assert_bok_keys, jbytes


def test_a2_create_byte_exact_literals(srv):
    """Covers FR-5, FR-8, FR-10, FR-11, A-2 — POST /api/böcker
    {"titel":"Pem","isbn":"978-0-00-000000-0","exemplar":2} answers 201 with
    the byte-exact bok literal of §Objects (key order id, titel, isbn,
    exemplar, tillgangliga; tillgangliga initially == exemplar); POST
    /api/medlemmar {"namn":"Tora"} answers byte-exact {"id": 1, "namn":
    "Tora"}; both GET lists then show the row, ascending id order, byte-
    exact in list form."""
    bok = b'{"id": 1, "titel": "Pem", "isbn": "978-0-00-000000-0", "exemplar": 2, "tillgangliga": 2}'
    r = srv.post("/api/böcker", json={"titel": "Pem", "isbn": "978-0-00-000000-0", "exemplar": 2})
    assert r.status_code == 201, "A-2: bok POST got {} ({!r})".format(r.status_code, r.text[:200])
    srv.expect_json_ct(r)
    assert_bok_keys(r.json())
    assert r.content == bok, \
        "A-2: bok body {!r} != byte-exact literal {!r}".format(r.content, bok)

    med = b'{"id": 1, "namn": "Tora"}'
    r = srv.post("/api/medlemmar", json={"namn": "Tora"})
    assert r.status_code == 201, "A-2: medlem POST got {}".format(r.status_code)
    srv.expect_json_ct(r)
    assert r.content == med, "A-2: medlem body {!r} != {!r}".format(r.content, med)

    r = srv.get("/api/böcker")
    assert r.content == b"[" + bok + b"]", \
        "A-2: GET /api/böcker {!r} != byte-exact list [{!r}]".format(r.content[:300], bok)
    r = srv.get("/api/medlemmar")
    assert r.content == b"[" + med + b"]", \
        "A-2: GET /api/medlemmar {!r} != [{!r}]".format(r.content, med)


def test_fr5_fields_stored_verbatim(srv):
    """Covers FR-5, Q8 — titel and isbn are stored EXACTLY as sent: no
    trimming, no case folding, no Unicode normalization. A titel with
    leading/trailing spaces and mixed case, and an isbn carrying åäö plus a
    hyphenated shape, echo byte-for-byte on the POST response and again on
    GET /api/böcker/<id> (the round trip through storage changes nothing)."""
    titel = "  Blandad CASE ÅÄÖ  "
    isbn = "978-Åäö-0000"
    r = srv.post("/api/böcker", json={"titel": titel, "isbn": isbn, "exemplar": 1})
    assert r.status_code == 201
    body = r.json()
    assert body["titel"] == titel and body["isbn"] == isbn, \
        "FR-5: fields must echo verbatim, got titel={!r} isbn={!r}".format(body["titel"], body["isbn"])
    assert titel.encode("utf-8") in r.content and isbn.encode("utf-8") in r.content, \
        "FR-5: wire must carry the sent bytes: {!r}".format(r.content[:300])
    g = srv.get("/api/böcker/1")
    assert g.status_code == 200 and g.json()["titel"] == titel and g.json()["isbn"] == isbn, \
        "FR-5: GET-by-id round trip altered a field: {!r}".format(g.text[:200])
    assert titel.encode("utf-8") in g.content, \
        "FR-5: stored bytes must be the sent bytes, GET body {!r}".format(g.content[:300])


def test_fr6_body_violation_battery(srv):
    """Covers FR-6, E1, E2, E3 — every POST /api/böcker body violation
    answers 400 {"error": "ogiltigt underlag"} and creates NOTHING: missing
    titel/isbn/exemplar, empty-string titel/isbn, non-string titel/isbn,
    a non-JSON body, string exemplar "2", JSON booleans true/false as
    exemplar (E1: a bool is NOT an integer here), float exemplar 100.0
    (E2: never coerced to 100), exemplar 0 and −1 (E3: ≥ 1 pinned). The
    list stays byte-exact b"[]" after the whole battery."""
    ok = {"titel": "x", "isbn": "y", "exemplar": 1}

    def swap(**over):
        body = dict(ok)
        body.update(over)
        return body

    bad_json = [
        {},                                             # everything missing
        swap(titel=None), swap(isbn=None), swap(exemplar=None),
        swap(titel=""), swap(isbn=""),                  # empty strings
        swap(titel=5), swap(isbn=3.3),                  # extra-typed
        {"titel": "x", "isbn": "y"},                    # exemplar missing
        swap(exemplar="2"),                             # string int
        swap(exemplar=True), swap(exemplar=False),      # E1: bool is not int
        swap(exemplar=100.0),                           # E2: float not coerced
        swap(exemplar=0), swap(exemplar=-1),            # E3: >= 1 pinned
    ]
    for body in bad_json:
        r = srv.post("/api/böcker", json=body)
        srv.expect_bytes(r, 400, ERR_UNDERLAG)
    r = srv.post("/api/böcker", data=b"not json at all")
    srv.expect_bytes(r, 400, ERR_UNDERLAG)

    assert srv.get("/api/böcker").content == b"[]", \
        "FR-6: a body violation must create nothing — list is {!r}".format(
            srv.get("/api/böcker").content[:200])
    # The minimum legal value survives the same battery context (E3).
    assert srv.add_bok("x", "y", 1)["exemplar"] == 1, \
        "E3: exemplar 1 is the minimum legal value and must be accepted"


def test_fr7_duplicate_and_nfd_isbn_legs(srv):
    """Covers FR-7, FR-5, E4, Q4, Q8 — duplicate ISBNs are LEGAL: two
    byte-identical isbn rows are independent böcker (no 409 anywhere on the
    route); an NFD isbn (o + U+0308) echoes the EXACT bytes sent (no NFC
    normalization anywhere — the POST body carries b"Stro\\xcc\\x88m"), an
    NFC "Ström" bok and an NFD "Ström" bok are two different isbn values
    and both creations succeed, and a byte-identical NFD duplicate is also
    legal. End state: four böcker with ids 1..4."""
    r1 = srv.post("/api/böcker", json={"titel": "A", "isbn": ISBN_NFC, "exemplar": 1})
    assert r1.status_code == 201, "FR-7: first bok got {}".format(r1.status_code)
    r2 = srv.post("/api/böcker", json={"titel": "B", "isbn": ISBN_NFC, "exemplar": 1})
    assert r2.status_code == 201, \
        "FR-7/Q4: a byte-identical isbn duplicate is legal, got {} ({!r})".format(r2.status_code, r2.text[:120])
    assert r2.json()["id"] == 2 and r2.json()["isbn"] == ISBN_NFC

    # E4: the NFD isbn hits the wire as decomposed bytes and must echo back
    # as decomposed bytes — no implicit unicodedata normalization.
    r3 = srv.post("/api/böcker", json={"titel": "C", "isbn": ISBN_NFD, "exemplar": 1})
    assert r3.status_code == 201, "E4: NFD-isbn bok got {} ({!r})".format(r3.status_code, r3.text[:120])
    assert ISBN_NFD_UTF8 in r3.content, \
        "E4/Q8: response must echo the exact NFD bytes sent, body {!r}".format(r3.content[:300])
    assert ISBN_NFC_UTF8 not in r3.content, \
        "E4/Q8: response silently NFC-normalized the isbn: {!r}".format(r3.content[:300])

    # Byte-identical NFD duplicate is also legal, and NFC/NFD are DIFFERENT
    # values (Q8) — the same string is never both.
    r4 = srv.post("/api/böcker", json={"titel": "D", "isbn": ISBN_NFD, "exemplar": 1})
    assert r4.status_code == 201 and r4.json()["id"] == 4, \
        "E4/FR-7: byte-identical NFD duplicate must be legal, got {}".format(r4.status_code)
    rows = srv.bok_json()
    assert [b["id"] for b in rows] == [1, 2, 3, 4] and \
        [b["isbn"] for b in rows] == [ISBN_NFC, ISBN_NFC, ISBN_NFD, ISBN_NFD], \
        "FR-7/E4: end state {!r}".format(rows)


def test_fr8_get_bok_unknown_id_404(srv):
    """Covers FR-8 — GET /api/böcker lists all böcker in ascending id order;
    GET /api/böcker/<id> returns the bok object; any other (well-formed,
    positive, never-created) id answers 404 with the byte-exact single-key
    body {"error": "boken finns inte"}."""
    srv.add_bok("Första", "a", 1)
    srv.add_bok("Andra", "b", 1)
    r = srv.get("/api/böcker/2")
    assert r.status_code == 200
    srv.expect_json_ct(r)
    assert_bok_keys(r.json())
    assert r.json() == {"id": 2, "titel": "Andra", "isbn": "b", "exemplar": 1, "tillgangliga": 1}, \
        "FR-8: GET-by-id body {!r}".format(r.json())
    err = srv.expect_bytes(srv.get("/api/böcker/777"), 404, ERR_BOK_404)
    assert err == ERR_BOK_404
    assert [b["id"] for b in srv.bok_json()] == [1, 2], "FR-8: list order must be ascending id"
