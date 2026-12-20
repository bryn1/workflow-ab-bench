"""FR-10 — statistik: the worked-example step-8 numbers, the as_of lens (E7),
input discipline, and the beläggning definition. Covers acceptance leg 12 +
the FR-10 definitional pins. as_of is a LENS, not history: dates filter the
kö side only; beläggning always reads the current register (E7)."""
from conftest import assert_detail, build_chain, vantetid_dagar


def test_statistik_worked_example_step_8(park, unit_id):
    """Covers FR-10 / acceptance leg 12 / Worked example step 8: after the
    chain, as_of=2026-03-15 gives bil platser {2,1,1,0,50.0}, bil kö {1,14,
    14.0} (D, anmäld 2026-03-01; the kopplad row is NOT kö-side), mc all
    zeros — the spec's example JSON verbatim."""
    build_chain(park, unit_id, upto=7)
    r = park.statistik(as_of="2026-03-15")
    assert r.status_code == 200, r.text
    assert r.json() == {
        "as_of": "2026-03-15",
        "platser": [
            {"yta": "bil", "antal_platser": 2, "antal_kopplade": 1,
             "antal_erbjudna": 1, "antal_lediga": 0, "belaggning_pct": 50.0},
            {"yta": "mc", "antal_platser": 0, "antal_kopplade": 0,
             "antal_erbjudna": 0, "antal_lediga": 0, "belaggning_pct": 0.0},
        ],
        "kor": [
            {"yta": "bil", "antal_i_ko": 1, "vantetid_dagar_max": 14,
             "vantetid_dagar_medel": 14.0},
            {"yta": "mc", "antal_i_ko": 0, "vantetid_dagar_max": 0,
             "vantetid_dagar_medel": 0.0},
        ],
    }, r.json()


def test_statistik_as_of_lens_boundaries(park, unit_id):
    """Covers FR-10 + E7 + acceptance leg 12: a row counts iff
    anmald_datum <= as_of (same day => counted, 0 days; day before => gone),
    and future rows are excluded; väntetid is the plain whole-day ISO
    difference. Beläggning ignores dates (current register always)."""
    uid = unit_id("2/1")
    assert park.join(uid, "bil", "2026-01-05").status_code == 201
    p1 = park.create_plats("P1", "bil", 25000).json()["id"]
    assert park.erbjud(p1).status_code == 201     # row becomes erbjuden: kö-side

    on_day = park.statistik(as_of="2026-01-05").json()
    assert on_day["kor"][0] == {"yta": "bil", "antal_i_ko": 1,
                                "vantetid_dagar_max": 0,
                                "vantetid_dagar_medel": 0.0}, on_day
    day_before = park.statistik(as_of="2026-01-04").json()
    assert day_before["kor"][0] == {"yta": "bil", "antal_i_ko": 0,
                                    "vantetid_dagar_max": 0,
                                    "vantetid_dagar_medel": 0.0}, day_before
    # E7: beläggning reads the CURRENT register regardless of the lens date
    assert day_before["platser"][0] == {"yta": "bil", "antal_platser": 1,
                                        "antal_kopplade": 0, "antal_erbjudna": 1,
                                        "antal_lediga": 0,
                                        "belaggning_pct": 0.0}, day_before

    # whole-day math against the spec's own definition (helper mirrors FR-10)
    later = park.statistik(as_of="2026-02-05").json()["kor"][0]
    assert later["vantetid_dagar_max"] == vantetid_dagar("2026-01-05", "2026-02-05") == 31, later


def test_statistik_as_of_validation_and_default(park, unit_id):
    """Covers FR-10 + acceptance leg 12 (input discipline): malformed as_of
    is the pinned 422; no as_of defaults to the server's date and answers 200
    (its VALUE is not pinned — spec §Data determinism hooks)."""
    assert_detail(park.statistik(as_of="2026-13-45"), 422,
                  "as_of måste vara ett giltigt ISO-datum (YYYY-MM-DD)")
    assert_detail(park.statistik(as_of="20260105"), 422,
                  "as_of måste vara ett giltigt ISO-datum (YYYY-MM-DD)")
    assert_detail(park.statistik(as_of="2026-01"), 422,
                  "as_of måste vara ett giltigt ISO-datum (YYYY-MM-DD)")

    r = park.statistik()
    assert r.status_code == 200, r.text
    body = r.json()
    assert isinstance(body["as_of"], str) and len(body["as_of"]) == 10, body["as_of"]
    int(body["as_of"][:4]) and int(body["as_of"][5:7]) and int(body["as_of"][8:10])


def test_statistik_belaggning_excludes_erbjudna(park, unit_id):
    """Covers FR-10's definition: belaggning_pct = round(kopplade*100/platser, 1)
    — an ERBJUDEN place is NOT belagd; antal_lediga subtracts BOTH kopplade and
    erbjudna; python round to one decimal (2/3 places => 66.7)."""
    a, b = unit_id("2/1"), unit_id("2/2")
    park.join(a, "bil", "2026-01-01")
    park.join(b, "bil", "2026-01-02")
    ids = [park.create_plats(n, "bil", 25000).json()["id"]
           for n in ("P1", "P2", "P3")]
    assert park.erbjud(ids[0]).status_code == 201     # A erbjuden
    assert park.accept(ids[0]).status_code == 200     # A kopplad  (1/3 belagd)
    assert park.erbjud(ids[1]).status_code == 201     # B erbjuden (not belagd)

    r = park.statistik(as_of="2026-06-01")
    assert r.status_code == 200, r.text
    bil = r.json()["platser"][0]
    assert bil == {"yta": "bil", "antal_platser": 3, "antal_kopplade": 1,
                   "antal_erbjudna": 1, "antal_lediga": 1,
                   "belaggning_pct": 33.3}, bil
    ko = r.json()["kor"][0]
    assert ko == {"yta": "bil", "antal_i_ko": 1, "vantetid_dagar_max": 150,
                  "vantetid_dagar_medel": 150.0}, ko  # only B (erbjuden, 01-02) is kö-side


def test_statistik_mc_independent_register(park, unit_id):
    """Covers FR-10's per-yta separation: mc places and mc kö rows never mix
    into the bil row and vice versa (offer onto the ONLY mc place from a
    bil-kö unit is legal via its own mc join; counts stay split)."""
    uid = unit_id("2/1")
    park.join(uid, "bil", "2026-01-01")
    park.join(uid, "mc", "2026-01-01")
    park.create_plats("P1", "bil", 25000)
    pmc = park.create_plats("M1", "mc", 12500).json()["id"]
    assert park.erbjud(pmc).status_code == 201

    r = park.statistik(as_of="2026-01-11").json()
    assert r["platser"] == [
        {"yta": "bil", "antal_platser": 1, "antal_kopplade": 0,
         "antal_erbjudna": 0, "antal_lediga": 1, "belaggning_pct": 0.0},
        {"yta": "mc", "antal_platser": 1, "antal_kopplade": 0,
         "antal_erbjudna": 1, "antal_lediga": 0, "belaggning_pct": 0.0}], r["platser"]
    assert r["kor"] == [
        {"yta": "bil", "antal_i_ko": 1, "vantetid_dagar_max": 10,
         "vantetid_dagar_medel": 10.0},
        {"yta": "mc", "antal_i_ko": 1, "vantetid_dagar_max": 10,
         "vantetid_dagar_medel": 10.0}], r["kor"]
