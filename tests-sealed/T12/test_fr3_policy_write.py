"""FR-3 — policies: full-replacement PUT (same validation order/messages as
FR-2, own-row polisnummer reuse legal), the pinned DELETE reference guard
("policyn refereras av skador", Q7/E6), freed-number reuse, and the stats
recompute on read after a PUT (acceptance #9).

There is NO close-operation and NO overlap-based 409 anywhere (Q6): overlap
only ever measures. Acceptance rows #8, #9.
"""
import pytest

from conftest import POLICY_A, POLICY_C


@pytest.fixture
def policy_a(fx):
    r = fx.create_policy(dict(POLICY_A))
    assert r.status_code == 201, r.text
    return r.json()


def _pbody(**over):
    body = dict(POLICY_A)
    body.update(over)
    return body


def test_put_policy_unknown_id_404(fx, policy_a):
    """FR-3: PUT on a non-existent id → 404 `policyn finns inte` as the whole
    body (also for a string path segment → framework 422 with list detail)."""
    r = fx.update_policy(policy_a["id"] + 9999, _pbody())
    assert r.status_code == 404, (r.status_code, r.text)
    assert r.json() == {"detail": "policyn finns inte"}, r.text
    r = fx.api.put("/api/forsakringar/policies/abc", json=_pbody())
    assert r.status_code == 422, r.text
    assert isinstance(r.json()["detail"], list), r.text  # non-int path param (§P-1)


def test_put_validates_like_create_and_stats_recompute(fx, policy_a):
    """FR-3 + acceptance #9: PUT keeps FR-2's validation (first-failing-check
    wins); a VALID replacement changes bolag+slut, answers 200 with the updated
    row, and GET statistik re-derives from the NEW period on read."""
    # validation mirror: bad slut date on PUT is the same pinned 422
    r = fx.update_policy(policy_a["id"], _pbody(slut="2026-09-31"))
    assert r.status_code == 422, r.text
    assert r.json() == {"detail": "slut måste vara ett giltigt ISO-datum (YYYY-MM-DD)"}, r.text

    # acceptance #9 leg: shrink the period to all of 2026 …
    r = fx.update_policy(policy_a["id"], _pbody(bolag="Folksam Försäkring",
                                                slut="2026-12-31"))
    assert r.status_code == 200, r.text
    row = r.json()
    assert row["bolag"] == "Folksam Försäkring" and row["slut"] == "2026-12-31"
    stats = fx.statistik(2026)
    assert stats.status_code == 200, stats.text
    # 2025-03-15..2026-12-31: 12 whole months × 25000 (jan–dec 2026 all covered)
    assert stats.json()["premie_ore"] == 12 * 25000, stats.text

    # … then close it down to 2026-05-31: exactly five months Jan–May.
    r = fx.update_policy(policy_a["id"], _pbody(slut="2026-05-31"))
    assert r.status_code == 200, r.text
    assert fx.statistik(2026).json()["premie_ore"] == 5 * 25000

    # Q6: shortening slut so 2025 covers ZERO months is legal and simply reads 0
    r = fx.update_policy(policy_a["id"], _pbody(start="2026-01-01", slut="2026-01-15"))
    assert r.status_code == 200, r.text
    assert fx.statistik(2025).json()["premie_ore"] == 0


def test_put_polisnummer_own_row_ok_other_row_409(fx, policy_a):
    """FR-3 / Q2: re-setting the row's OWN polisnummer is valid; any OTHER row
    holding it 409s with the same byte-exact message."""
    r = fx.update_policy(policy_a["id"], _pbody(premie_manad_ore=26000))
    assert r.status_code == 200, r.text  # same number as the same row → fine
    assert r.json()["premie_manad_ore"] == 26000

    other = fx.create_policy(_pbody(polisnummer="SYRS-KLON-2"))
    assert other.status_code == 201, other.text
    r = fx.update_policy(other.json()["id"], _pbody(polisnummer="SYRS-A-1"))
    assert r.status_code == 409, (r.status_code, r.text)
    assert r.json() == {"detail": "polisnummer SYRS-A-1 finns redan"}, r.text


def test_delete_guarded_by_skador_then_operator_path_reuse(fx, policy_a):
    """FR-3 / Q7 / acceptance #8: while ANY skada references the policy,
    DELETE → 409 `policyn refereras av skador` (no cascade). Operator path:
    delete the skada (FR-5: always deletable), then the policy 204, and the
    freed polisnummer is reusable 201. Unknown id → 404."""
    pol_id = policy_a["id"]
    sk = fx.create_skada({"anmald": "2025-07-01", "beskrivning": "Vattenskada kök",
                          "policy_id": pol_id})
    assert sk.status_code == 201, sk.text
    sk_id = sk.json()["id"]

    r = fx.delete_policy(pol_id)
    assert r.status_code == 409, (r.status_code, r.text)
    assert r.json() == {"detail": "policyn refereras av skador"}, r.text

    # E6: nothing cascades — the skada is still there after the refused delete
    assert len(fx.list_skador().json()["items"]) == 1
    assert len(fx.list_policies().json()["items"]) == 1

    assert fx.delete_skada(sk_id).status_code == 204
    assert fx.delete_policy(pol_id).status_code == 204
    assert fx.list_policies().json()["items"] == []

    # freed number is reusable (Q2: the registry is a live list)
    r = fx.create_policy(dict(POLICY_C))
    assert r.status_code == 201, r.text
    r2 = fx.create_policy(_pbody())  # POLICY_A body incl. freed "SYRS-A-1"
    assert r2.status_code == 201, r2.text

    # an id not in the table (never created or already deleted) is the 404
    # side of the delete — no cascade, no silent 204.
    r = fx.delete_policy(99999)
    assert r.status_code == 404, (r.status_code, r.text)
    assert r.json() == {"detail": "policyn finns inte"}, r.text
