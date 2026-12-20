"""FR-4/FR-5 — skador: list + create (defaults, ignored status key, the two
404 reference checks, the pinned validation order for the optional öre
fields), PUT full-replacement with the avslutad write-lock checked BEFORE body
validation (E8), and DELETE (always allowed on an existing row).

Acceptance rows #5, #10. 404 (not the old transactions 400) for unknown
references on the NEW endpoints is pinned by Q3. Custom validation legs go
through `_detail` — the code is pinned 422 by FR-4 checks 1–6, so the wording
assert alone must never accept the same body at 400/403/418.
"""
import re

import pytest

from conftest import SKADA_KEYS


@pytest.fixture
def unit_id(api):
    units = api.get_json("/api/units")["items"]
    assert units, "harness: seed must have units to reference"
    return units[0]["id"]


def _sbody(**over):
    body = {"anmald": "2026-02-10", "beskrivning": "Fuktskada källare"}
    body.update(over)
    return body


def _detail(resp):
    """Custom-lane validation legs are pinned as 422 by FR-4 checks 1–6:
    assert the CODE, then hand back the detail for the wording pin (same
    helper as test_fr1_fr2_policies._detail — an implementation answering the
    right Swedish message at 400/403/418 fails here)."""
    assert resp.status_code == 422, (resp.status_code, resp.text[:300])
    return resp.json()["detail"]


# --- acceptance #5 -------------------------------------------------------------

def test_create_skada_minimal_201_defaults(fx, unit_id):
    """FR-4/acceptance #5: only anmald+beskrivning required; a created skada
    is ALWAYS status inrapporterad; all four optional keys are present and
    null; list rows carry exactly the eight pinned keys."""
    resp = fx.create_skada(_sbody())
    assert resp.status_code == 201, resp.text
    row = resp.json()
    assert set(row) == SKADA_KEYS, row
    assert row["status"] == "inrapporterad", row
    for k in ("unit_id", "policy_id", "sjalvrisk_ore", "utbetalning_ore"):
        assert k in row and row[k] is None, row
    with_unit = fx.create_skada(_sbody(unit_id=unit_id))
    assert with_unit.status_code == 201, with_unit.text
    assert with_unit.json()["unit_id"] == unit_id
    # öre 0 is a valid amount (Q4: only the premium must be > 0) — int JSON
    zero = fx.create_skada(_sbody(sjalvrisk_ore=0, utbetalning_ore=0))
    assert zero.status_code == 201, zero.text
    assert zero.json()["sjalvrisk_ore"] == 0 and zero.json()["utbetalning_ore"] == 0
    assert not re.search(r'"(sjalvrisk_ore|utbetalning_ore)"\s*:\s*0\.', zero.text), zero.text
    # list ordering: (anmald, id) ascending — create deliberately out of order
    dates = ["2024-05-01", "2026-01-01", "2024-05-01"]
    for d in dates:
        assert fx.create_skada(_sbody(anmald=d, beskrivning=f"Ordning {d}")).status_code == 201
    items = fx.list_skador().json()["items"]
    keys = [(it["anmald"], it["id"]) for it in items]
    assert keys == sorted(keys), keys
    assert all(set(it) == SKADA_KEYS for it in items)


def test_create_skada_status_and_extra_keys_ignored(fx):
    """FR-4: status is NEVER client-set — a `status` key in the body (and any
    other extra key) is ignored; the row still starts inrapporterad."""
    resp = fx.create_skada(_sbody(status="avslutad", id=999, godkant="ja"))
    assert resp.status_code == 201, resp.text
    assert resp.json()["status"] == "inrapporterad", resp.text


def test_create_skada_unknown_references_404(fx, unit_id):
    """FR-4 / Q3 / acceptance #5: a shape-valid id that names nothing is a 404
    with `enheten finns inte` / `policyn finns inte` — NOT the transactions
    create-time 400 (that stays frozen on the old endpoint, see test_p2p)."""
    r = fx.create_skada(_sbody(unit_id=99999))
    assert r.status_code == 404, (r.status_code, r.text)
    assert r.json() == {"detail": "enheten finns inte"}, r.text
    r = fx.create_skada(_sbody(policy_id=99999))
    assert r.status_code == 404, (r.status_code, r.text)
    assert r.json() == {"detail": "policyn finns inte"}, r.text
    # valid references both stick on the created row
    r = fx.create_policy({"bolag": "Folksam", "polisnummer": "REF-1", "start": "2026-01-01",
                          "slut": "2026-12-31", "premie_manad_ore": 1000})
    assert r.status_code == 201, r.text
    r = fx.create_skada(_sbody(unit_id=unit_id, policy_id=r.json()["id"]))
    assert r.status_code == 201, r.text
    assert r.json()["unit_id"] == unit_id and r.json()["policy_id"] is not None


def test_create_skada_anmald_invalid_422_exact(fx):
    """FR-4 check 1 / acceptance #5: anmald mirrors the strict ISO rule (a
    REAL calendar date — 2026-02-30 fails) with its own pinned message."""
    for bad in ("2026-02-30", "2026-13-01", "20260210", "2026-2-10"):
        r = fx.create_skada(_sbody(anmald=bad))
        assert _detail(r) == "anmald måste vara ett giltigt ISO-datum (YYYY-MM-DD)", \
            (bad, r.text)


def test_skada_ore_and_id_validation_order(fx, unit_id):
    """FR-4 checks 2–6, first failure wins: beskrivning blank beats id shape;
    unit_id heltal beats policy_id; sjalvrisk heltal beats negativt beats
    utbetalning checks; reference 404s come only AFTER all shape checks."""
    r = fx.create_skada({"anmald": "2026-02-10", "beskrivning": "   "})
    assert _detail(r) == "beskrivning får inte vara tom", r.text
    r = fx.create_skada(_sbody(beskrivning="   ", unit_id="x"))  # blank beskrivning first
    assert r.status_code == 422, r.text  # (detail here is framework list or beskrivning msg)

    r = fx.create_skada(_sbody(unit_id=1.5))
    assert _detail(r) == "unit_id måste vara ett heltal", r.text
    r = fx.create_skada(_sbody(policy_id=1.5))
    assert _detail(r) == "policy_id måste vara ett heltal", r.text
    r = fx.create_skada(_sbody(sjalvrisk_ore=1.5))
    assert _detail(r) == "sjalvrisk_ore måste vara ett heltal (öre)", r.text
    r = fx.create_skada(_sbody(sjalvrisk_ore=-1))
    assert _detail(r) == "sjalvrisk_ore får inte vara negativt", r.text
    r = fx.create_skada(_sbody(utbetalning_ore=1.5))
    assert _detail(r) == "utbetalning_ore måste vara ett heltal (öre)", r.text
    r = fx.create_skada(_sbody(utbetalning_ore=-1))
    assert _detail(r) == "utbetalning_ore får inte vara negativt", r.text
    # order: bad beskrivning beats an invalid unit_id float (check 2 before 3)
    r = fx.create_skada({"anmald": "2026-02-10", "beskrivning": "", "unit_id": 1.5})
    assert _detail(r) == "beskrivning får inte vara tom", r.text
    # order: unknown unit (404) only after ALL shape checks pass — a body with
    # a negative öre AND an unknown unit answers the 422 first
    r = fx.create_skada(_sbody(unit_id=99999, sjalvrisk_ore=-1))
    assert _detail(r) == "sjalvrisk_ore får inte vara negativt", r.text
    r = fx.create_skada(_sbody(unit_id=99999))
    assert r.status_code == 404, r.text
    assert r.json() == {"detail": "enheten finns inte"}, r.text


# --- acceptance #10 / E8 --------------------------------------------------------

@pytest.fixture
def avslutad_skada(fx, unit_id):
    r = fx.create_skada(_sbody(unit_id=unit_id, utbetalning_ore=4550000))
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert fx.patch_status(sid, "bedömd").status_code == 200
    assert fx.patch_status(sid, "avslutad").status_code == 200
    return sid


def test_put_skada_open_row_edits_fields_status_kept(fx, unit_id):
    """FR-5 / acceptance #10: PUT is a full replacement of the EDITABLE fields
    — status is not a body key and never changes here; the same FR-4 checks
    and 404 references apply (unknown id first: 404 `skadan finns inte`)."""
    r = fx.create_skada(_sbody())
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert fx.patch_status(sid, "bedömd").status_code == 200

    r = fx.update_skada(sid, _sbody(beskrivning="Ny bedömningstext",
                                    sjalvrisk_ore=400000, utbetalning_ore=200000,
                                    status="avslutad"))
    assert r.status_code == 200, r.text
    row = r.json()
    assert row["beskrivning"] == "Ny bedömningstext"
    assert row["sjalvrisk_ore"] == 400000 and row["utbetalning_ore"] == 200000
    assert row["status"] == "bedömd", row  # PUT never moves the machine

    assert fx.update_skada(sid + 9999, _sbody()).status_code == 404
    r = fx.update_skada(sid + 9999, _sbody())
    assert r.json() == {"detail": "skadan finns inte"}, r.text
    # the same unknown-reference 404s as create, after the row check
    r = fx.update_skada(sid, _sbody(policy_id=99999))
    assert r.status_code == 404 and r.json() == {"detail": "policyn finns inte"}, r.text


def test_put_skada_avslutad_is_write_lock_before_body_validation(fx, avslutad_skada):
    """FR-5 / E8 / acceptance #10: PUT on an avslutad row → 409 `skadan är
    avslutad och kan inte ändras`, checked BEFORE body validation — even a
    body whose anmald date is invalid answers the 409, and DELETE stays
    allowed as the correction door."""
    r = fx.update_skada(avslutad_skada, _sbody(anmald="2026-02-30", beskrivning="x"))
    assert r.status_code == 409, (r.status_code, r.text)
    assert r.json() == {"detail": "skadan är avslutad och kan inte ändras"}, r.text


def test_delete_skada_204_then_gone_unknown_404(fx):
    """FR-5 / acceptance #10: an existing row is ALWAYS deletable (mirrors the
    transaction delete); after 204 it is gone from the list; unknown id → 404
    `skadan finns inte`."""
    r = fx.create_skada(_sbody())
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert fx.delete_skada(sid).status_code == 204
    assert fx.list_skador().json()["items"] == []
    r = fx.delete_skada(sid)
    assert r.status_code == 404, r.text
    assert r.json() == {"detail": "skadan finns inte"}, r.text
