"""T08 CSV goods-in import: FR-26..FR-29, EB-7, EB-8, EB-9, Q2.

`rad` is the 1-based PHYSICAL line number (header is line 1).
"""

HEADER = "artikel,datum,antal,enhetspris_kr"


def test_import_worked_example_response(srv):
    """FR-27/FR-29 seed import: exact response AND the created batches land in lager."""
    srv.add_article("Kanelbulle", 30)
    srv.add_article("Kardemummabulle", 10)
    srv.add_batch(1, 100, "3.50", "2026-01-05")
    srv.add_batch(1, 50, "4.00", "2026-01-05")
    srv.add_batch(1, 40, "4.25", "2026-01-12")
    from conftest import SEED_CSV
    r = srv.import_csv(SEED_CSV)
    assert r.status_code == 200
    assert r.json() == {
        "imported": 3,
        "skipped": [
            {"rad": 5, "orsak": "okänd artikel"},
            {"rad": 6, "orsak": "felaktigt datum"},
            {"rad": 7, "orsak": "felaktigt antal"},
        ],
    }, "worked-example import response, verbatim (skipped in file order)"
    art1 = srv.get("/api/articles/1/lager").json()
    assert art1 == [
        {"batch_id": 1, "datum": "2026-01-05", "antal": 100, "enhetspris_kr": "3.50"},
        {"batch_id": 2, "datum": "2026-01-05", "antal": 50, "enhetspris_kr": "4.00"},
        {"batch_id": 3, "datum": "2026-01-12", "antal": 40, "enhetspris_kr": "4.25"},
        {"batch_id": 5, "datum": "2026-01-20", "antal": 10, "enhetspris_kr": "3.75"},
    ], "row 'kanelbulle' lands as batch 5 on article 1 (FR-8 name rule, FR-27)"
    art2 = srv.get("/api/articles/2/lager").json()
    assert art2 == [
        {"batch_id": 4, "datum": "2026-02-01", "antal": 25, "enhetspris_kr": "6.00"},
        {"batch_id": 6, "datum": "2026-02-03", "antal": 25, "enhetspris_kr": "6.00"},
    ], "duplicate-style row 4 imports as its own batch 6 (FR-29)"


def test_import_whole_file_errors(srv):
    """FR-26 / EB-7: header/framing/encoding faults → 400 with zero imports; header-only → 200/0."""
    srv.add_article("Kanelbulle", 0)
    good_row = "Kanelbulle,2026-01-05,5,3.50\n"
    bad_files = [
        ("wrong header", srv.post_csv(("artikel,datum,antal,pris\n" + good_row).encode("utf-8"))),
        ("empty file", srv.post_csv(b"")),
        ("missing file part", srv.post_csv((HEADER + "\n" + good_row).encode("utf-8"), part_name="annan")),
        ("not multipart (no content-type)", srv.post_csv((HEADER + "\n" + good_row).encode("utf-8"), raw=True)),
        ("not multipart (text/plain)", srv.post_csv((HEADER + "\n" + good_row).encode("utf-8"),
                                                    raw=True, headers={"Content-Type": "text/plain"})),
        ("not valid UTF-8", srv.post_csv(b"artikel,datum,antal,enhetspris_kr\nKanelbulle,2026-01-05,5,\xff\xfe3.50\n")),
    ]
    for label, r in bad_files:
        assert r.status_code == 400, "{} must be 400, got {}".format(label, r.status_code)
        assert isinstance(r.json(), dict) and "error" in r.json()
        assert srv.get("/api/articles/1/lager").json() == [], "{} must import nothing".format(label)
    only_header = srv.post_csv((HEADER + "\n").encode("utf-8"))
    assert only_header.status_code == 200
    assert only_header.json() == {"imported": 0, "skipped": []}


def test_import_row_reasons_fixed_check_order(srv):
    """FR-28 / EB-8: check order artikel→datum→antal→pris; first failure names the reason."""
    srv.add_article("Kanelbulle", 0)
    body = "\n".join([
        HEADER,
        "Stockholmsmuggla,2026-99-99,-2,zzz",   # rad 2: all four bad → artikel first
        "Kanelbulle,2026-02-30,0,x",             # rad 3: datum+antal+pris bad → datum first
        "Kanelbulle,2026-01-05,x,1.0",           # rad 4: antal+pris bad → antal first
        "Kanelbulle,2026-01-05,-3,4.0",          # rad 5: signed qty not ^[0-9]+$ → antal
        "Kanelbulle,2026-01-05,5,4.0",           # rad 6: only price bad → pris
        "Kanelbulle,2026-01-05,5",               # rad 7: 3 fields → felaktig rad
        "Kanelbulle,2026-01-05,5,3.50,extra",    # rad 8: 5 fields → felaktig rad
        "Kanelbulle,2026-01-05,1,3.50",          # rad 9: valid
    ]).encode("utf-8")
    r = srv.post_csv(body)
    assert r.status_code == 200
    assert r.json() == {
        "imported": 1,
        "skipped": [
            {"rad": 2, "orsak": "okänd artikel"},
            {"rad": 3, "orsak": "felaktigt datum"},
            {"rad": 4, "orsak": "felaktigt antal"},
            {"rad": 5, "orsak": "felaktigt antal"},
            {"rad": 6, "orsak": "felaktigt pris"},
            {"rad": 7, "orsak": "felaktig rad"},
            {"rad": 8, "orsak": "felaktig rad"},
        ],
    }, "skipped rows verbatim, in file order, with physical rad numbers"
    assert srv.get("/api/articles/1/lager").json() == [
        {"batch_id": 1, "datum": "2026-01-05", "antal": 1, "enhetspris_kr": "3.50"},
    ], "valid rows import while bad rows skip"


def test_import_rad_numbering_trims_and_blank_lines(srv):
    """FR-27/FR-28: CRLF-safe, fields trimmed, blank lines ignored, rad = physical line."""
    srv.add_article("Kanelbulle", 0)
    body = "\r\n".join([
        HEADER,
        "",                                        # rad 2: empty → ignored
        "  Kanelbulle , 2026-01-05 , 5 , 3.50 ",   # rad 3: padded → imports
        "Okänd,2026-01-05,5,3.50",                 # rad 4: skipped (pins physical rad)
        "   ",                                     # rad 5: whitespace-only → ignored
        "Kanelbulle,2026-01-06,2,4.00",            # rad 6: imports
        "",                                        # trailing newline: safe
    ]).encode("utf-8")
    r = srv.post_csv(body)
    assert r.status_code == 200
    assert r.json() == {"imported": 2, "skipped": [{"rad": 4, "orsak": "okänd artikel"}]}, (
        "blank lines count neither as imported nor skipped, but rad stays physical")
    assert srv.get("/api/articles/1/lager").json() == [
        {"batch_id": 1, "datum": "2026-01-05", "antal": 5, "enhetspris_kr": "3.50"},
        {"batch_id": 2, "datum": "2026-01-06", "antal": 2, "enhetspris_kr": "4.00"},
    ]


def test_import_name_equivalence_and_duplicates(srv):
    """EB-9 / FR-29 / Q2: padded+case variants resolve; identical rows create SEPARATE batches."""
    srv.add_article("Kanelbulle", 0)
    body = "\n".join([
        HEADER,
        "kanelbulle,2026-01-05,25,6.00",
        " Kanelbulle ,2026-01-05,25,6.00",   # identical duplicate → counts twice (Q2)
        "KANELBULLE,2026-01-06,1,1.00",
    ]).encode("utf-8")
    r = srv.post_csv(body)
    assert r.status_code == 200
    assert r.json() == {"imported": 3, "skipped": []}
    ship = srv.ship(1, 30)
    assert ship["lines"] == [
        {"batch_id": 1, "datum": "2026-01-05", "antal": 25, "enhetspris_kr": "6.00", "kostnad_kr": "150.00"},
        {"batch_id": 2, "datum": "2026-01-05", "antal": 5, "enhetspris_kr": "6.00", "kostnad_kr": "30.00"},
    ], "two 25s as two batches: a 30 shipment takes 25+5, each with its own line (Q2)"
    assert ship["cogs_kr"] == "180.00"
