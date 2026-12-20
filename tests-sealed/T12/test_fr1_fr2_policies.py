"""FR-1/FR-2 — fresh-seed posture + policies list/create, the pinned validation
order, öre-integer discipline, and the byte-exact duplicate 409.

Acceptance rows #1, #2, #4. All Swedish messages asserted as the FULL error
body's `detail` at a HARD 422 (spec FR-2: every custom check answers 422 —
`_detail` asserts the code before returning the detail; the same shape rule
from §Context: manual raises keep {"detail": <str>}), never a substring — the
messages are pinned verbatim by FR-2.
"""
import re

from conftest import POLICY_A, POLICY_KEYS


def _pbody(**over):
    body = dict(POLICY_A)
    body.update(over)
    return body


def _detail(resp):
    """Custom-lane validation legs are pinned as 422 BY THE SPEC (FR-2 checks
    1–7): assert the CODE, then hand back the detail for the wording pin — an
    implementation answering the right message at 400/403/418 fails here."""
    assert resp.status_code == 422, (resp.status_code, resp.text[:300])
    return resp.json()["detail"]


# --- acceptance #1 -------------------------------------------------------------

def test_fresh_seed_new_lists_empty_and_stats_zero(fx):
    """FR-1/FR-11/acceptance #1: a fresh seed has NO policy or skade rows and
    every in-range year answers 200 zeros (E7 — state, not error)."""
    r = fx.list_policies()
    assert r.status_code == 200, r.text
    assert r.json() == {"items": []}, r.text
    r = fx.list_skador()
    assert r.status_code == 200, r.text
    assert r.json() == {"items": []}, r.text
    r = fx.statistik(2024)
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"ar", "antal_skador", "summa_utbetalning_ore", "premie_ore"}, body
    assert body == {"ar": 2024, "antal_skador": 0,
                    "summa_utbetalning_ore": 0, "premie_ore": 0}, body
    # a second in-range year with no data is likewise zeros (clarifications Q5)
    assert fx.statistik(2026).json()["premie_ore"] == 0


# --- acceptance #2 -------------------------------------------------------------

def test_create_policy_201_exact_key_set_ore_is_int(fx):
    """FR-2/acceptance #2: create returns 201 with EXACTLY the six pinned keys
    and the stored premium is a JSON integer (Q8 — no float artifacts)."""
    resp = fx.create_policy(_pbody(premie_manad_ore=25000))
    assert resp.status_code == 201, resp.text
    row = resp.json()
    assert set(row) == POLICY_KEYS, row
    assert row["bolag"] == POLICY_A["bolag"]
    assert row["polisnummer"] == "SYRS-A-1"
    assert row["start"] == "2025-03-15" and row["slut"] == "2026-09-30"
    assert row["premie_manad_ore"] == 25000
    assert isinstance(row["premie_manad_ore"], int) and not isinstance(row["premie_manad_ore"], bool)
    assert not re.search(r'"premie_manad_ore"\s*:\s*\d+\.', resp.text), resp.text
    # GET list echoes it, sorted by ascending id, same key set
    lst = fx.list_policies()
    assert lst.status_code == 200, lst.text
    items = lst.json()["items"]
    assert [it["id"] for it in items] == sorted(it["id"] for it in items)
    assert len(items) == 1 and set(items[0]) == POLICY_KEYS


def test_duplicate_polisnummer_409_byte_exact(fx):
    """FR-2/FR-3/acceptance #2 + Q2: the SECOND create carrying a held
    polisnummer 409s with `polisnummer <value> finns redan` as the WHOLE body;
    uniqueness is over the number ALONE, case-SENSITIVE (Q2)."""
    first = fx.create_policy(_pbody())
    assert first.status_code == 201, first.text
    dup = fx.create_policy(_pbody(bolag="IF Skadeförsäkring", start="2026-01-01",
                                  slut="2026-12-31", premie_manad_ore=1))
    assert dup.status_code == 409, (dup.status_code, dup.text)
    assert dup.json() == {"detail": "polisnummer SYRS-A-1 finns redan"}, dup.text
    # different bolag may NOT share the number either (Q2); a different case MAY
    other_case = fx.create_policy(_pbody(polisnummer="syrs-a-1"))
    assert other_case.status_code == 201, other_case.text
    # two overlapping PERIODS are legal data (Q1 — overlap never blocks a write)
    ok = fx.create_policy(_pbody(polisnummer="SYRS-A-1b"))
    assert ok.status_code == 201, ok.text


# --- acceptance #4 -------------------------------------------------------------

def test_policy_date_shape_and_calendar_422s(fx):
    """FR-2 checks 1–2 / P-2: start and slut must be exact `YYYY-MM-DD` AND a
    real calendar date; each failing field has its own pinned message."""
    for bad in ("2025-13-01", "2025-02-30", "20250315", "2025-3-15", ""):
        resp = fx.create_policy(_pbody(start=bad, polisnummer=f"X-{bad}"))
        assert _detail(resp) == "start måste vara ett giltigt ISO-datum (YYYY-MM-DD)", \
            (bad, resp.text)
        resp = fx.create_policy(_pbody(slut=bad, polisnummer=f"Y-{bad}"))
        assert _detail(resp) == "slut måste vara ett giltigt ISO-datum (YYYY-MM-DD)", \
            (bad, resp.text)


def test_slut_before_start_422_same_day_period_valid(fx):
    """FR-2 check 3: slut < start → the pinned period message; the SAME-DAY
    period is VALID (acceptance #4) and is later proven a 1-month policy by
    test_fr7 boundaries."""
    resp = fx.create_policy(_pbody(start="2026-06-15", slut="2026-06-14"))
    assert _detail(resp) == "slut måste vara senare än eller samma dag som start", resp.text
    same = fx.create_policy(_pbody(polisnummer="SYRS-DAY", start="2025-05-05", slut="2025-05-05"))
    assert same.status_code == 201, same.text


def test_premie_ore_integer_discipline(fx):
    """FR-2 checks 6–7 + Q8: integer-valued numbers (25000, 25000.0) are
    accepted and stored as JSON ints; 25000.5 → the heltal message; <=0 → the
    >0 message (the premium is the ONLY öre field that must be positive)."""
    ok = fx.create_policy(_pbody(premie_manad_ore=25000.0))
    assert ok.status_code == 201, ok.text
    assert ok.json()["premie_manad_ore"] == 25000
    assert isinstance(ok.json()["premie_manad_ore"], int)
    assert not re.search(r'"premie_manad_ore"\s*:\s*\d+\.', ok.text), ok.text

    resp = fx.create_policy(_pbody(premie_manad_ore=25000.5))
    assert _detail(resp) == "premie_manad_ore måste vara ett heltal (öre)", resp.text
    for bad in (0, -1):
        resp = fx.create_policy(_pbody(premie_manad_ore=bad))
        assert _detail(resp) == "premie_manad_ore måste vara större än 0", \
            (bad, resp.text)


def test_policy_validation_order_and_blank_and_missing_keys(fx):
    """FR-2 pinned order — the FIRST failing check raises, so mixed-invalid
    bodies have ONE deterministic response — plus blank-string rules (checks
    4–5) and the framework-default 422 for a MISSING required key (§FR-2
    final bullet: body `{"detail": [...]}`, identical to existing endpoints)."""
    # start wins over everything else
    resp = fx.create_policy({"bolag": "", "polisnummer": "", "start": "2025-13-01",
                             "slut": "2025-13-02", "premie_manad_ore": 0})
    assert _detail(resp) == "start måste vara ett giltigt ISO-datum (YYYY-MM-DD)", resp.text
    # slut date wins over period/blank/premie when start is valid
    resp = fx.create_policy({"bolag": "", "polisnummer": "", "start": "2025-01-01",
                             "slut": "2025-02-30", "premie_manad_ore": -5})
    assert _detail(resp) == "slut måste vara ett giltigt ISO-datum (YYYY-MM-DD)", resp.text
    # period beats blank strings
    resp = fx.create_policy({"bolag": "", "polisnummer": "", "start": "2025-05-05",
                             "slut": "2025-05-04", "premie_manad_ore": -1})
    assert _detail(resp) == "slut måste vara senare än eller samma dag som start", resp.text
    # bolag blank beats polisnummer blank and premie checks
    resp = fx.create_policy({"bolag": "   ", "polisnummer": "", "start": "2025-01-01",
                             "slut": "2025-01-02", "premie_manad_ore": 0})
    assert _detail(resp) == "bolag får inte vara tomt", resp.text
    # polisnummer blank beats the premie checks
    resp = fx.create_policy({"bolag": "Folksam", "polisnummer": " ", "start": "2025-01-01",
                             "slut": "2025-01-02", "premie_manad_ore": 0})
    assert _detail(resp) == "polisnummer får inte vara tomt", resp.text
    # non-integer premie beats <=0 semantics (it is not a number at all)
    resp = fx.create_policy({"bolag": "Folksam", "polisnummer": "P-1", "start": "2025-01-01",
                             "slut": "2025-01-02", "premie_manad_ore": -0.5})
    assert _detail(resp) == "premie_manad_ore måste vara ett heltal (öre)", resp.text
    # missing required KEY → framework default 422: detail is a LIST (shape
    # pinned by §Context; identical to the existing endpoints' behavior)
    resp = fx.create_policy({"bolag": "Folksam", "polisnummer": "P-2",
                             "start": "2025-01-01", "slut": "2025-01-02"})
    assert resp.status_code == 422, resp.text
    assert isinstance(resp.json()["detail"], list), resp.text
