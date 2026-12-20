"""FR-3 — price config GET/POST /api/laddning/pris (shape from FR-2).

The price nyckeltal is a STRING with exactly two decimals, strictly positive
(clarifications §Pris-konfigurationen); "0.00" is deliberately REJECTED (422,
pinned by the acceptance surface — NOT a 400: spec pins 422 with the one byte-
exact Swedish message for every pris failure). A fresh database answers the
default "2.50" straight from the DDL DEFAULT (FR-1).
"""
from conftest import MSG_PRIS


def test_fr3_fresh_seed_pris_is_default_250(lad):
    """Covers FR-3 / acceptance #1: GET pris on a fresh seed is 200 with the
    body {"pris_kr_per_kwh": "2.50"} — the DDL default, exact shape."""
    resp = lad.pris_get()
    assert resp.status_code == 200, (resp.status_code, resp.text)
    assert resp.json() == {"pris_kr_per_kwh": "2.50"}, resp.text


def test_fr3_post_new_price_returns_and_persists(lad):
    """Covers FR-3: POST {"pris_kr_per_kwh": "3.75"} → 200 with the same shape
    and the new value; the very next GET echoes "3.75" (one source of truth).
    Any shape-legal strictly-positive two-decimal string roundtrips
    byte-identically (clarifications §Pris: the string form IS the nyckeltal)."""
    resp = lad.pris_post("3.75")
    assert resp.status_code == 200, (resp.status_code, resp.text)
    assert resp.json() == {"pris_kr_per_kwh": "3.75"}, resp.text

    after = lad.pris_get()
    assert after.status_code == 200, after.text
    assert after.json() == {"pris_kr_per_kwh": "3.75"}, after.text

    for good in ("0.01", "100.00", "999999999.99"):
        r = lad.pris_post(good)
        assert r.status_code == 200, (good, r.status_code, r.text)
        assert r.json() == {"pris_kr_per_kwh": good}, (good, r.text)
        assert lad.pris_get().json() == {"pris_kr_per_kwh": good}, good


def test_fr3_zero_price_rejected_422(lad):
    """Covers FR-3 / clarifications: "0.00" is shape-legal but NOT strictly
    greater than zero → 422 with the byte-exact pris message (spec FR-3,
    pinned code 422 — the brief's "400/422 per spec" resolves to 422)."""
    resp = lad.pris_post("0.00")
    assert resp.status_code == 422, (resp.status_code, resp.text)
    assert resp.json() == {"detail": MSG_PRIS}, resp.text
    # and the stored nyckeltal is untouched: still the default (FR-3)
    assert lad.pris_get().json() == {"pris_kr_per_kwh": "2.50"}


def test_fr3_malformed_prices_all_422_same_detail(lad):
    """Covers FR-2 shape + FR-3: a JSON number, "2.5", "2,50", "-1.00", "1.000",
    "" and a missing key ALL answer 422 with the one byte-exact message
    (the FR-2 shape rule: ^[0-9]+\\.[0-9]{2}$ + strictly positive)."""
    for bad in (3.75, 1, "2.5", "2,50", "-1.00", "1.000", "", "abc", None):
        resp = lad.pris_post(bad)
        assert resp.status_code == 422, (bad, resp.status_code, resp.text)
        assert resp.json() == {"detail": MSG_PRIS}, (bad, resp.text)
    # FR-3: the key itself is required — a body without it is the same 422
    resp = lad.pris_post_bare({})
    assert resp.status_code == 422, (resp.status_code, resp.text)
    assert resp.json() == {"detail": MSG_PRIS}, resp.text
    # nothing bad was stored
    assert lad.pris_get().json() == {"pris_kr_per_kwh": "2.50"}
