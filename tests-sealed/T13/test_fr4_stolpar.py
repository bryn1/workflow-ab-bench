"""FR-4 — stolpar POST/GET /api/laddning/stolpar, validation order "first
failure wins" (FR-4 steps 1–4), byte-exact 409 detail, E8 uniqueness pins.

`enhet_id` is a REQUIRED key whose value may be null (FR-4); the number check
runs BEFORE the unit checks, so a body failing both yields the nummer 422.
Uniqueness is byte-exact and case-sensitive (E8).
"""
from conftest import (
    MSG_ENHET_404,
    MSG_ENHET_ID,
    MSG_NUMMER,
    msg_stolpe_dup,
)


def test_fr4_fresh_stolpar_empty_then_create_ids_ascending(lad):
    """Covers FR-4 / acceptance #2: GET stolpar on a fresh seed is [] ; creating
    P1 (enhet_id null) and P2 (enhet_id 1) both answer 201 with the row
    {"id","nummer","enhet_id"}; ids are ascending rowids; GET returns the items
    sorted by id ascending."""
    empty = lad.stolpar_get()
    assert empty.status_code == 200, empty.text
    assert empty.json() == {"items": []}, empty.text

    r1 = lad.stolpe_create("P1", None)
    assert r1.status_code == 201, (r1.status_code, r1.text)
    row1 = r1.json()
    assert row1["nummer"] == "P1" and row1["enhet_id"] is None, row1

    r2 = lad.stolpe_post({"nummer": "P2", "enhet_id": 1})
    assert r2.status_code == 201, (r2.status_code, r2.text)
    row2 = r2.json()
    assert row2["nummer"] == "P2" and row2["enhet_id"] == 1, row2

    listing = lad.stolpar_get().json()
    assert [it["id"] for it in listing["items"]] == [row1["id"], row2["id"]], listing
    assert row2["id"] > row1["id"], listing  # ascending rowids (FR-1 pin)


def test_fr4_duplicate_byte_exact_409(lad):
    """Covers FR-4 step 4 / acceptance #2: a byte-exact duplicate nummer is 409
    with {"detail": "laddstolpe med nummer P1 finns redan"} — {nummer} inserted
    verbatim; the register keeps exactly one row."""
    assert lad.stolpe_create("P1", None).status_code == 201
    dup = lad.stolpe_create("P1", None)
    assert dup.status_code == 409, (dup.status_code, dup.text)
    assert dup.json() == {"detail": msg_stolpe_dup("P1")}, dup.text
    # zero side effect: still exactly one stolpe
    assert len(lad.stolpar_get().json()["items"]) == 1


def test_fr4_nummer_shape_and_e8_uniqueness(lad):
    """Covers FR-4 step 1 + E8: "" and " " (whitespace-only after .strip()) and
    a 65-char string are the 422 nummer message; "P1" and "p1" are TWO stolpar
    (byte-exact, case-sensitive uniqueness); a number-shaped "1" is legal."""
    for bad in ("", " ", "x" * 65):
        resp = lad.stolpe_post({"nummer": bad, "enhet_id": None})
        assert resp.status_code == 422, (bad[:12], resp.status_code, resp.text)
        assert resp.json() == {"detail": MSG_NUMMER}, (bad[:12], resp.text)

    assert lad.stolpe_create("P1", None).status_code == 201
    assert lad.stolpe_create("p1", None).status_code == 201   # E8: differs by case
    assert lad.stolpe_create("1", None).status_code == 201    # E8: number-shaped ok
    assert lad.stolpe_create("x" * 64, None).status_code == 201  # 64 is the max
    assert len(lad.stolpar_get().json()["items"]) == 4


def test_fr4_enhet_id_validation(lad):
    """Covers FR-4 steps 2–3: enhet_id must be int-or-null (JSON booleans are
    NOT ints) — else 422 enhet_id message; an integer with no such unit is 404
    {"detail": "enheten finns inte"} (clarifications §Okänd enhet: a MISSING
    REFERENT is 404, not 400/422). The key itself is required (FR-4)."""
    for bad in ("1", 1.0, True, False, [1]):
        resp = lad.stolpe_post({"nummer": "P9", "enhet_id": bad})
        assert resp.status_code == 422, (bad, resp.status_code, resp.text)
        assert resp.json() == {"detail": MSG_ENHET_ID}, (bad, resp.text)

    resp = lad.stolpe_post({"nummer": "P9", "enhet_id": 99})
    assert resp.status_code == 404, (resp.status_code, resp.text)
    assert resp.json() == {"detail": MSG_ENHET_404}, resp.text

    # FR-4: "enhet_id" is a REQUIRED key (its value may be null)
    resp = lad.stolpe_post({"nummer": "P9"})
    assert resp.status_code == 422, (resp.status_code, resp.text)
    assert resp.json()["detail"] in (MSG_ENHET_ID, MSG_NUMMER), resp.text
    assert lad.stolpar_get().json() == {"items": []}  # nothing stored


def test_fr4_validation_order_first_failure_wins(lad):
    """Covers FR-4 order (1 nummer-shape, 2 enhet_id shape, 3 enhet 404,
    4 dup 409 — "first failure wins" is contractual): a body with a bad nummer
    AND unknown enhet yields the nummer message; an unknown-unit body with an
    EXISTING nummer yields the enhet 404 — the 409 dup must not preempt it;
    an enhet shape error with an existing nummer yields the enhet 422 — the
    409 dup must not preempt that either."""
    assert lad.stolpe_create("P1", None).status_code == 201

    both = lad.stolpe_post({"nummer": "", "enhet_id": 99})
    assert both.status_code == 422, (both.status_code, both.text)
    assert both.json() == {"detail": MSG_NUMMER}, both.text

    dup_and_missing_unit = lad.stolpe_post({"nummer": "P1", "enhet_id": 99})
    assert dup_and_missing_unit.status_code == 404, dup_and_missing_unit.text
    assert dup_and_missing_unit.json() == {"detail": MSG_ENHET_404}

    dup_and_bad_unit_shape = lad.stolpe_post({"nummer": "P1", "enhet_id": "1"})
    assert dup_and_bad_unit_shape.status_code == 422, dup_and_bad_unit_shape.text
    assert dup_and_bad_unit_shape.json() == {"detail": MSG_ENHET_ID}

    # exactly one stolpe still (every failed POST had zero side effects)
    assert len(lad.stolpar_get().json()["items"]) == 1
