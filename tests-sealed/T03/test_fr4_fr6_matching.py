"""T03 sealed acceptance — FR-4 automatic matching rule (tokens, tolerance,
Swedish case folding), FR-5 precedence, FR-6 one-to-one. Live HTTP only.

MC 13495 dispositions applied here: the FR-4(a) month-scoping, the å/ä/ö-fold
and the surname-delimiter false-green rows are fixed with new legs below.
FR-6's "automatic pass never re-touches an already-covered fee / manually
linked deposit" clause is SKIPPED per the dispatch ruling as already covered
by the POST-path 409 leg test_fr6_second_deposit_on_covered_fee_409 — do not
read that leg as automatic-pass coverage (recorded in the freeze record)."""
import pytest


def test_fr4_auto_match_by_designation(api):
    """Covers FR-4. Acceptance item 2: CSV row 2024-06-05,1280.00,
    "Inbetalning 1/1" -> unit 1/1 "matchad", kalla "automatisk",
    inbetalt_belopp 1280.0, antal_matchade 1."""
    api.upload_ok('2024-06-05,1280.00,inflow,avgift,"Inbetalning 1/1",,BG-1')
    row = api.unit_row("2024-06", "1/1")
    assert row["status"] == "matchad", "designation token must auto-match: %r" % (row,)
    assert row["kalla"] == "automatisk"
    assert row["inbetalt_belopp"] == pytest.approx(1280.0, abs=0.01)
    assert row["transaktion_id"] is not None
    assert api.recon_ok("2024-06")["sammanfattning"]["antal_matchade"] == 1
    assert api.obundna_ids("2024-06") == [], "matched deposit leaves the unlinked list"


def test_fr4_month_scoping_deposit_month_only(api):
    """Covers FR-4(a) (MC 13495 P3: previously pinned only by accident).
    The deposit's OWN calendar month must equal the month of the fee it
    matches, both directions in one test: a 1280.00 "Betalning 1/1" deposit
    dated 2024-05-05 matches the 2024-05 fee (in-month) and must NOT match
    the identical 1280.00 2024-06 fee (month-blind matchers die here)."""
    api.upload_ok('2024-05-05,1280.00,inflow,avgift,"Betalning 1/1",,M1')
    row5 = api.unit_row("2024-05", "1/1")
    assert row5["status"] == "matchad", (
        "FR-4(a): in-month token+amount deposit must match 2024-05: %r" % (row5,))
    row6 = api.unit_row("2024-06", "1/1")
    assert row6["status"] == "ej matchad", (
        "FR-4(a): a deposit dated 2024-05 must never match the 2024-06 fee, "
        "identical amount and token notwithstanding: %r" % (row6,))
    assert api.recon_ok("2024-06")["obundna_transaktioner"] == []
    assert api.recon_ok("2024-05")["sammanfattning"]["antal_matchade"] == 1


def test_fr4_tolerance_inclusive_at_one_kr(api):
    """Covers FR-4. |belopp - forvantad| <= 1.00 inclusive (unit 1/1 = 1280.00):
    1279.00 matchad (-1.00), 1278.99 ej matchad (-1.01), 1280.99 matchad (+0.99),
    1281.00 matchad (+1.00 exactly), 1281.01 ej matchad (+1.01) — the
    0.99/1.00/1.01 boundaries on both sides."""
    api.upload_ok(
        "2024-03-05,1279.00,inflow,avgift,Betalning 1/1,,T1\n"
        "2024-04-05,1278.99,inflow,avgift,Betalning 1/1,,T2\n"
        "2024-05-05,1280.99,inflow,avgift,Betalning 1/1,,T3\n"
        "2024-07-05,1281.00,inflow,avgift,Betalning 1/1,,T4\n"
        "2024-09-05,1281.01,inflow,avgift,Betalning 1/1,,T5\n")
    for manad, matched in (("2024-03", True), ("2024-04", False),
                           ("2024-05", True), ("2024-07", True),
                           ("2024-09", False)):
        row = api.unit_row(manad, "1/1")
        expect = "matchad" if matched else "ej matchad"
        assert row["status"] == expect, (
            "tolerance boundary wrong for %s: %r" % (manad, row))
        if not matched:
            assert len(api.obundna_ids(manad)) == 1, (
                "out-of-tolerance deposit must stay visible in obundna (%s)" % manad)


def test_fr4_surname_token_case_insensitive(api):
    """Covers FR-4. A surname of the current rights holder is a token and
    matching ignores case: lowercase "inbetalning lindqvist" matches unit 1/1."""
    api.upload_ok('2024-09-10,1280.00,inflow,avgift,"inbetalning lindqvist",,BG-3')
    row = api.unit_row("2024-09", "1/1")
    assert row["status"] == "matchad", (
        "case-insensitive surname token must match: %r" % (row,))
    assert row["kalla"] == "automatisk"


def test_fr4_uppercase_surname_fold(api):
    """Covers FR-4 case folding (MC 13495 P2). The fold must be exercised on
    the bank's uppercase style, not just lowercase. Blind-safe: the live
    surname is read from the reconciliation roster (FR-3 pins efternamn); if
    any seeded unit carries a diacritic surname (å/ä/ö) the UPPER-CASED
    diacritic name is uploaded and the Swedish fold must carry it — an
    ASCII-only fold (byte upper / A-Z map) fails here, not in production.
    The freeze record pins that the seed roster at HEAD 9a9402f (Lindqvist,
    Nilsson, Johansson, Eriksson, Andersson, Persson, Svensson, Gustafsson,
    Olsson, Larsson) contains NO diacritic surname, so the reachable leg
    here asserts the UPPER-CASED spec-pinned "LINDQVIST" and the non-ASCII
    half of the fold stays reading-pinned only (recorded)."""
    roster = api.recon_ok("2025-03")["enheter"]
    by_name = {}
    for e in roster:
        if e["efternamn"] and e["forvantad_belopp"] is not None:
            by_name.setdefault(e["efternamn"], []).append(e)
    target = None
    namn = None
    for name, rows_ in sorted(by_name.items()):
        if len(rows_) == 1 and any(c in "åäöÅÄÖ" for c in name):
            target, namn = rows_[0], name
            break
    if target is None:
        target = api.unit_row("2025-03", "1/1")
        namn = "Lindqvist"  # surname pinned by the spec's seed hooks
    api.upload_ok('2025-03-06,%.2f,inflow,avgift,"Betalning %s",,FL-1'
                  % (target["forvantad_belopp"], namn.upper()))
    row = api.unit_row("2025-03", target["beteckning"])
    assert row["status"] == "matchad", (
        "upper-cased surname token %r must fold and match %s: %r"
        % (namn.upper(), target["beteckning"], row))
    assert row["kalla"] == "automatisk"
    assert api.recon_ok("2025-03")["sammanfattning"]["antal_matchade"] == 1


def test_fr4_surname_token_delimiter_negative(api):
    """Covers FR-4(c) surname delimiter rule (MC 13495 P2: previously only the
    designation half of the boundary rule was tested). A surname token must be
    delimited by start/end or non-letter characters: "Betalning Nilssonsson"
    contains spec-pinned surname "Nilsson" (unit 1/2) followed by letters, so
    it must NOT match — plain-substring surname matching dies here while the
    correct rule keeps the deposit unlinked. Amount 2000.00 is the exact
    spec-pinned 2024 fee of 1/2 (50 m² × 40 kr/m²), so only the delimiter rule
    can save the assertion."""
    api.upload_ok('2024-08-05,2000.00,inflow,avgift,"Betalning Nilssonsson",,DL-1')
    row = api.unit_row("2024-08", "1/2")
    assert row["status"] == "ej matchad", (
        "letter-adjacent surname occurrence must not match: %r" % (row,))
    assert len(api.obundna_ids("2024-08")) == 1, (
        "FR-6: the rejected deposit stays in obundna_transaktioner")
    assert api.recon_ok("2024-08")["sammanfattning"]["antal_matchade"] == 0


def test_fr4_digit_adjacent_designation_negative(api):
    """Covers FR-4. Acceptance item 4 negative / E8: "avgift 11/1" and
    "avgift 1/12" (1280.00, 2024-10) do NOT match designation "1/1"; both
    deposits remain unlinked and nothing matches."""
    api.upload_ok(
        '2024-10-05,1280.00,inflow,avgift,"avgift 11/1",,N1\n'
        '2024-10-06,1280.00,inflow,avgift,"avgift 1/12",,N2\n')
    row = api.unit_row("2024-10", "1/1")
    assert row["status"] == "ej matchad", (
        "digit-adjacent tokens must not match 1/1: %r" % (row,))
    assert len(api.obundna_ids("2024-10")) == 2
    assert api.recon_ok("2024-10")["sammanfattning"]["antal_matchade"] == 0


def test_fr4_csv_without_beskrivning_never_autos(api):
    """Covers FR-4. Acceptance item 11 / E7: CSV without the beskrivning column
    imports exactly as today ({imported,skipped}); its deposits never
    auto-match and the manual link (FR-7) is their only path."""
    j = api.upload_ok(
        "2024-06-05,1280.00,inflow,avgift,,BG-9\n",
        header="datum,belopp,riktning,kategori,enhet,referens")
    assert j["imported"] == 1, "description-less CSV must import as today: %r" % (j,)
    row = api.unit_row("2024-06", "1/1")
    assert row["status"] == "ej matchad", (
        "a deposit with no beskrivning can never satisfy FR-4(c)")
    dep = api.single_obundna("2024-06")
    unit11 = api.unit_row("2024-06", "1/1")
    r = api.link(dep["id"], unit11["unit_id"], "2024-06")
    assert r.status_code == 201, (
        "manual link must be the working path: %s %s" % (r.status_code, r.text[:200]))
    assert api.unit_row("2024-06", "1/1")["status"] == "matchad"


def test_fr5_leftmost_designation_token_wins(api):
    """Covers FR-5. Acceptance item 5 / E1: 2024-11 deposit 3520.00
    "Återkopiering 1/5 6/6" (both units expected 3520.00) links to 1/5
    (leftmost designation token); 6/6 stays ej matchad; exactly one link.
    FR-5's FIRST precedence key (exact over tolerance-only) is unreachable
    through the documented data hooks (clarifications Q1) — recorded gap,
    do not read these two legs as full FR-5 coverage."""
    api.upload_ok('2024-11-12,3520.00,inflow,avgift,"Återkopiering 1/5 6/6",,PX-1')
    r5 = api.unit_row("2024-11", "1/5")
    r6 = api.unit_row("2024-11", "6/6")
    assert r5["forvantad_belopp"] == pytest.approx(3520.0, abs=0.01)
    assert r6["forvantad_belopp"] == pytest.approx(3520.0, abs=0.01)
    assert r5["status"] == "matchad" and r5["kalla"] == "automatisk", (
        "leftmost designation must win: 1/5=%r 6/6=%r" % (r5, r6))
    assert r6["status"] == "ej matchad" and r6["transaktion_id"] is None
    assert api.recon_ok("2024-11")["sammanfattning"]["antal_matchade"] == 1
    assert api.obundna_ids("2024-11") == [], "the one deposit is linked, not unlinked"


def test_fr5_designation_token_beats_surname_token(api):
    """Covers FR-5. Designation token wins over surname token: one deposit
    (3520.00, both units expected 3520.00) citing the current holder of 1/5
    by surname AND "6/6" by designation must link 6/6, not 1/5."""
    ef5 = api.unit_row("2024-12", "1/5")["efternamn"]
    assert isinstance(ef5, str) and ef5.strip(), (
        "seed must name a rights holder for 1/5 to form this scenario")
    assert "/" not in ef5, "defensive: surname must not itself contain a designation"
    api.upload_ok(
        '2024-12-12,3520.00,inflow,avgift,"%s 6/6",,PX-2' % ef5)
    r5 = api.unit_row("2024-12", "1/5")
    r6 = api.unit_row("2024-12", "6/6")
    assert r6["status"] == "matchad", (
        "designation token must beat surname token: 1/5=%r 6/6=%r" % (r5, r6))
    assert r6["kalla"] == "automatisk"
    assert r5["status"] == "ej matchad"


def test_fr6_two_deposits_one_fee_earlier_datum_wins(api):
    """Covers FR-6 / acceptance item 6: two deposits can cover one booked fee —
    the earlier datum wins, the loser stays in obundna_transaktioner, the fee
    shows exactly one link."""
    api.upload_ok(
        '2024-06-05,1280.00,inflow,avgift,"Betalning 1/1",,D1\n'
        '2024-06-10,1280.00,inflow,avgift,"Betalning 1/1",,D2\n')
    row = api.unit_row("2024-06", "1/1")
    assert row["status"] == "matchad", "one of the deposits must cover the fee"
    loser = api.single_obundna("2024-06")
    assert loser["datum"] == "2024-06-10", (
        "earlier datum must win the link; loser must be the later deposit")
    assert row["transaktion_id"] is not None
    assert row["transaktion_id"] != loser["id"], "no double-link: %r" % (row,)


def test_fr6_second_deposit_on_covered_fee_409(api):
    """Covers FR-6. E3 second half: linking another deposit onto an
    already-covered booked fee -> 409 "avgiften är redan matchad för den
    enheten och månaden". Per the dispatch ruling this POST-path leg is also
    the suite's coverage of the "already holds any link" clause (MC 13495
    FR-6 row: SKIPPED as already-covered; automatic-pass re-run semantics
    ride on the same one-to-one invariant)."""
    api.upload_ok('2024-06-05,1280.00,inflow,avgift,"Inbetalning 1/1",,A1')
    linked = api.unit_row("2024-06", "1/1")
    assert linked["status"] == "matchad" and linked["kalla"] == "automatisk"
    api.upload_ok("2024-06-06,1280.00,inflow,avgift,kvarstad,,A2")
    dep2 = api.single_obundna("2024-06")
    unit11 = api.unit_row("2024-06", "1/1")
    r = api.link(dep2["id"], unit11["unit_id"], "2024-06")
    assert r.status_code == 409, (
        "covered booked fee must reject a second link, got %s %s"
        % (r.status_code, r.text[:200]))
    assert "avgiften är redan matchad för den enheten och månaden" in r.text, (
        "FR-6/E3 pins the Swedish 409 message")
