"""FR-1 / FR-2 — the parking register: empty posture, POST legs, pinned 422s.

Covers acceptance legs 1–2 of corpus-draft/T10/spec.md. All Swedish strings
byte-exact per the FR-2 pinning; money is integer öre (FR-1, clarifications
"Money is integer öre").
"""
from conftest import assert_detail, items_of


def test_fresh_seed_empty_posture(park):
    """Covers acceptance leg 1: on a fresh seed both registers are EMPTY and
    statistik answers the FR-10 fixed zero-shape — both yta-typers always
    present, counts 0, pct/medel 0.0, never null/404 (clarifications "Empty kö
    and empty register")."""
    assert items_of(park.plats()) == []
    assert items_of(park.ko()) == []

    r = park.statistik(as_of="2026-03-15")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data == {
        "as_of": "2026-03-15",
        "platser": [
            {"yta": "bil", "antal_platser": 0, "antal_kopplade": 0,
             "antal_erbjudna": 0, "antal_lediga": 0, "belaggning_pct": 0.0},
            {"yta": "mc", "antal_platser": 0, "antal_kopplade": 0,
             "antal_erbjudna": 0, "antal_lediga": 0, "belaggning_pct": 0.0},
        ],
        "kor": [
            {"yta": "bil", "antal_i_ko": 0, "vantetid_dagar_max": 0,
             "vantetid_dagar_medel": 0.0},
            {"yta": "mc", "antal_i_ko": 0, "vantetid_dagar_max": 0,
             "vantetid_dagar_medel": 0.0},
        ],
    }


def test_post_plats_happy_exact_row(park):
    """Covers FR-1/FR-2 + acceptance leg 2: 201 returns the full FR-1 row
    (status "ledig", unit_id/beteckning null, öre integer); GET platser lists
    rows by id ascending with EXACTLY the seven pinned keys."""
    r = park.create_plats("P1", "bil", 25000)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body == {"id": body["id"], "nummer": "P1", "yta": "bil",
                    "manadsavgift_ore": 25000, "status": "ledig",
                    "unit_id": None, "beteckning": None}, body
    assert isinstance(body["manadsavgift_ore"], int), "money must be integer öre"

    r2 = park.create_plats("P2", "mc", 12500)
    assert r2.status_code == 201, r2.text
    assert r2.json()["id"] > body["id"], "ids ascend with insertion"

    items = items_of(park.plats())
    assert [it["nummer"] for it in items] == ["P1", "P2"], items
    for it in items:
        assert set(it) == {"id", "nummer", "yta", "manadsavgift_ore",
                           "status", "unit_id", "beteckning"}, it


def test_duplicate_nummer_409_case_sensitive(park):
    """Covers FR-2 + acceptance leg 2 + clarifications "Duplicate place
    number": a second POST with an existing nummer is 409 with the units-idiom
    message; numbers compare byte-exact — "P1" and "p1" are two doors."""
    assert park.create_plats("P1").status_code == 201
    dup = park.create_plats("P1")
    assert_detail(dup, 409, "nummer P1 finns redan")

    other = park.create_plats("p1")
    assert other.status_code == 201, (other.status_code, other.text)
    assert len(items_of(park.plats())) == 2, items_of(park.plats())


def test_post_plats_422_validation_strings(park):
    """Covers FR-2 + acceptance leg 2 + E8: blank nummer, unknown yta, and
    negative / non-integer öre answer 422 with the pinned Swedish strings
    (byte-exact). Nothing is created by a rejected POST."""
    assert_detail(park.create_plats("  "), 422, "nummer får inte vara tomt")
    assert_detail(park.create_plats(""), 422, "nummer får inte vara tomt")
    assert_detail(park.create_plats("P1", yta="båt"), 422,
                  "yta måste vara bil eller mc")
    oere = "manadsavgift_ore måste vara ett heltal (öre) och får inte vara negativt"
    assert_detail(park.create_plats("P1", manadsavgift_ore=-1), 422, oere)
    assert_detail(park.create_plats("P1", manadsavgift_ore=250.5), 422, oere)
    assert items_of(park.plats()) == [], "a rejected POST must create nothing"
