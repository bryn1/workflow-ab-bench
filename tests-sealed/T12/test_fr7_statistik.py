"""FR-7/FR-8 — GET /api/forsakringar/statistik/{ar}: the year statistics.

THE core leg of this task: the PINNED month-overlap rule
    policy [start, slut] covers calendar month m of year ar  iff
    start <= (sista dagen i m)  AND  slut >= (första dagen i m)
and premie_ore = Σ premie_manad_ore × (antal täckta månader) — pure integer
arithmetic, no rounding, no day-pro-rating. FR-8's hand-derived table is
reproduced EXACTLY (clarifications Q1: overlapping policies BOTH count in
full; Q5: empty year is 200 zeros; E2/E3: single-day periods and the
month-seam boundaries).

Acceptance rows #3, #7, #11, #12. Money legs assert exact JSON INTEGERS (Q8 —
no float artifact may appear anywhere in the arithmetic).
"""
import calendar
import re

import pytest

from conftest import POLICY_A, POLICY_B, POLICY_C, STATISTIK_KEYS


@pytest.fixture
def abc_policies(fx):
    """Create the spec's worked-example trio A, B, C (FR-8)."""
    for p in (POLICY_A, POLICY_B, POLICY_C):
        r = fx.create_policy(dict(p))
        assert r.status_code == 201, r.text


def _stats(fx, ar):
    r = fx.statistik(ar)
    assert r.status_code == 200, (ar, r.status_code, r.text)
    body = r.json()
    assert set(body) == STATISTIK_KEYS, body
    # öre-integer discipline (Q8): every money/count value is a JSON int and
    # the served body carries no float rendering of them.
    for k in ("antal_skador", "summa_utbetalning_ore", "premie_ore"):
        v = body[k]
        assert isinstance(v, int) and not isinstance(v, bool), (k, v, type(v))
    assert not re.search(r'"(antal_skador|summa_utbetalning_ore|premie_ore)"\s*:\s*-?\d+\.', r.text), r.text
    return body


# --- acceptance #3 + E1/Q1: FR-8's table, every row, overlap counted twice -----

def test_premie_table_and_overlap_exact(fx):
    """FR-8/acceptance #3/E1/Q1, built up in dependency order: C ALONE gives
    2025 = 3×30000 = 90000; adding A (period 2025-03-15..2026-09-30) — whose
    months mars–dec 2025 overlap C juni–aug — raises 2025 to 250000 + 90000 =
    340000: overlapping policies BOTH count IN FULL, no dedup, no primary
    policy (Q1). B (2024-01-01..2024-02-29, leap) gives 2024 = 2×10000 =
    20000. 2026: A = januari–september = 9 mån × 25000 = 225000 (the ticket's
    trace check); 2027: zero — an empty year is a STATE, answered 200."""
    r = fx.create_policy(dict(POLICY_C))
    assert r.status_code == 201, r.text
    assert _stats(fx, 2025)["premie_ore"] == 90000
    assert _stats(fx, 2024)["premie_ore"] == 0

    r = fx.create_policy(dict(POLICY_A))
    assert r.status_code == 201, r.text
    # A starts mid-March yet MARS counts (start 03-15 ≤ 03-31): 10 mån × 25000
    assert _stats(fx, 2025)["premie_ore"] == 250000 + 90000

    r = fx.create_policy(dict(POLICY_B))
    assert r.status_code == 201, r.text
    assert _stats(fx, 2024)["premie_ore"] == 20000

    assert _stats(fx, 2026)["premie_ore"] == 225000  # okt–dec uncovered: 09-30 < 10-01
    z = _stats(fx, 2027)
    assert z["premie_ore"] == 0
    assert z == {"ar": 2027, "antal_skador": 0, "summa_utbetalning_ore": 0, "premie_ore": 0}


# --- acceptance #7: skador attribution by anmald year, all statuses ------------

def test_skador_attribution_all_statuses_null_as_zero(fx):
    """FR-7/acceptance #7: a skada belongs to the year its anmald falls in
    (Q8 attribution), antal counts ALL THREE statuses, and a null utbetalning
    counts as 0 in summa — never by closing (there is no closing date)."""
    x = fx.create_skada({"anmald": "2025-12-20", "beskrivning": "X: takläckage",
                         "utbetalning_ore": 3000000})
    y = fx.create_skada({"anmald": "2026-01-05", "beskrivning": "Y: rötskada",
                         "utbetalning_ore": 1550000})
    z = fx.create_skada({"anmald": "2026-06-01", "beskrivning": "Z: giovane",
                         "utbetalning_ore": None})
    assert x.status_code == y.status_code == z.status_code == 201
    xid, yid, zid = x.json()["id"], y.json()["id"], z.json()["id"]

    # push statuses apart: X→bedömd, Y→bedömd→avslutad, Z stays inrapporterad
    assert fx.patch_status(xid, "bedömd").status_code == 200
    assert fx.patch_status(yid, "bedömd").status_code == 200
    assert fx.patch_status(yid, "avslutad").status_code == 200

    s2025 = _stats(fx, 2025)
    assert s2025["antal_skador"] == 1 and s2025["summa_utbetalning_ore"] == 3000000, s2025
    s2026 = _stats(fx, 2026)
    assert s2026["antal_skador"] == 2, s2026          # Z (null payout) counted
    assert s2026["summa_utbetalning_ore"] == 1550000, s2026  # null adds 0
    # advancing X further must not move it out of 2025 (attribution is anmald)
    assert fx.patch_status(xid, "avslutad").status_code == 200
    assert _stats(fx, 2025) ["antal_skador"] == 1
    assert _stats(fx, 2027) == {"ar": 2027, "antal_skador": 0,
                               "summa_utbetalning_ore": 0, "premie_ore": 0}


# --- acceptance #11 / E2/E3/E4: single-day periods and month-seam boundaries ---

def test_one_day_periods_and_month_seam_boundaries(fx):
    """FR-7/acceptance #11: a ONE-DAY policy covers exactly the month it
    touches (E2: 2026-06-15..15 → June only, 12345 öre); E3: a period starting
    on the LAST day of a month covers that month (2026-01-31 counts January),
    and ending on the FIRST day covers that month (2026-02-01..02-01 counts
    February). A month is covered by a single overlapping day."""
    r = fx.create_policy({"bolag": "E2", "polisnummer": "E2-JUN", "start": "2026-06-15",
                          "slut": "2026-06-15", "premie_manad_ore": 12345})
    assert r.status_code == 201, r.text
    assert _stats(fx, 2026)["premie_ore"] == 12345

    # last day of January: start 01-31 ≤ sista dagen (01-31) → January counts
    r = fx.create_policy({"bolag": "E3a", "polisnummer": "E3-JAN", "start": "2026-01-31",
                          "slut": "2026-01-31", "premie_manad_ore": 700})
    assert r.status_code == 201, r.text
    assert _stats(fx, 2026)["premie_ore"] == 12345 + 700

    # first day of February: slut 02-01 ≥ första dagen (02-01) → February counts
    r = fx.create_policy({"bolag": "E3b", "polisnummer": "E3-FEB", "start": "2026-02-01",
                          "slut": "2026-02-01", "premie_manad_ore": 800})
    assert r.status_code == 201, r.text
    assert _stats(fx, 2026)["premie_ore"] == 12345 + 700 + 800

    # E4 leap-year: B-style 2024-01-01..2024-02-29 → exactly 2 months; the
    # helper rejects 2024-02-30 as slut (422), never a silently-skipped row.
    r = fx.create_policy({"bolag": "E4", "polisnummer": "E4-LEAP", "start": "2024-01-01",
                          "slut": "2024-02-29", "premie_manad_ore": 10000})
    assert r.status_code == 201, r.text
    assert _stats(fx, 2024)["premie_ore"] == 20000
    r = fx.create_policy({"bolag": "E4", "polisnummer": "E4-BAD", "start": "2024-01-01",
                          "slut": "2024-02-30", "premie_manad_ore": 1})
    assert r.status_code == 422, r.text
    assert r.json() == {"detail": "slut måste vara ett giltigt ISO-datum (YYYY-MM-DD)"}, r.text


# --- acceptance #12: year errors mirror the existing redovisning idiom ----------

def test_year_out_of_range_404_and_non_integer_422_parity(fx):
    """FR-7/P-3/acceptance #12: outside 1900–2999 → 404 `okänt år` (same
    idiom/message as GET /api/redovisning/{ar}); a non-integer path segment →
    the FastAPI default 422 with detail LIST — identical SHAPE to
    GET /api/redovisning/abc today."""
    for ar in ("3000", "1899", "0"):
        r = fx.statistik(ar)
        assert r.status_code == 404, (ar, r.status_code, r.text)
        assert r.json() == {"detail": "okänt år"}, (ar, r.text)
    # in-range extremes are state, not error (E7)
    assert fx.statistik(1900).status_code == 200
    assert fx.statistik(2999).status_code == 200

    for path, ref in (("/api/forsakringar/statistik/abc", "/api/redovisning/abc"),
                      ("/api/forsakringar/statistik/2026-01", "/api/redovisning/2026-01")):
        r, ref_r = fx.api.get(path), fx.api.get(ref)
        assert r.status_code == 422, (path, r.status_code, r.text)
        assert ref_r.status_code == 422, (ref, ref_r.status_code)
        assert isinstance(r.json()["detail"], list), r.text
        assert isinstance(ref_r.json()["detail"], list), ref_r.text


def test_stats_rule_reference_table_against_api(fx, abc_policies):
    """Adversarial restatement: an INDEPENDENT recomputation of the pinned
    rule (calendar.monthrange here, straight from FR-7's text) must agree with
    the API for every year in the example's span — a suite that only repeats
    the four pinned sums would also pass a coincidentally-right off-by-one."""
    policies = fx.list_policies().json()["items"]
    assert len(policies) == 3

    def covered_months(p, ar):
        n = 0
        for m in range(1, 13):
            first = f"{ar}-{m:02d}-01"
            last = f"{ar}-{m:02d}-{calendar.monthrange(ar, m)[1]:02d}"
            if p["start"] <= last and p["slut"] >= first:
                n += 1
        return n

    for ar in (2023, 2024, 2025, 2026, 2027, 2028):
        expect = sum(p["premie_manad_ore"] * covered_months(p, ar) for p in policies)
        assert _stats(fx, ar)["premie_ore"] == expect, (ar, expect)
