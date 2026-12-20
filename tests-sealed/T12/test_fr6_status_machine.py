"""FR-6 — the pinned status machine: forward-only, ONE step per PATCH.

Machine words: inrapporterad → bedömd → avslutad are the ONLY legal steps.
Every other transition answers a DIFFERENT byte-exact 409: skip → the step
message, any backwards-or-same-word → `status kan inte gå bakåt`, anything
out of avslutad (incl. avslutad→avslutad) → the write-lock message. A word
outside the three → 422 (checked BEFORE the machine); unknown id → 404 first.
Acceptance row #6, edges E8/E9.
"""
import pytest

WORDS = ("inrapporterad", "bedömd", "avslutad")


@pytest.fixture
def fresh_skada(fx):
    r = fx.create_skada({"anmald": "2026-03-03", "beskrivning": "Maskinskada tvättp"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _row(fx, sid):
    items = fx.list_skador().json()["items"]
    return next(it for it in items if it["id"] == sid)


def test_forward_one_step_200_each(fx, fresh_skada):
    """FR-6: inrapporterad→bedömd and bedömd→avslutad each answer 200 with the
    UPDATED row; only this endpoint moves status (a GET never mutates)."""
    r = fx.patch_status(fresh_skada, "bedömd")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "bedömd", r.text
    assert _row(fx, fresh_skada)["status"] == "bedömd"

    # a GET in between changes nothing (FR-6 last sentence)
    assert fx.list_skador().status_code == 200
    assert _row(fx, fresh_skada)["status"] == "bedömd"

    r = fx.patch_status(fresh_skada, "avslutad")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "avslutad", r.text
    assert _row(fx, fresh_skada)["status"] == "avslutad"


def test_skip_one_step_is_409_with_step_message(fx, fresh_skada):
    """FR-6 / Q8 wording: inrapporterad→avslutad (skipping bedömning) is the
    audit trail the board does NOT want → 409 with the full step message."""
    r = fx.patch_status(fresh_skada, "avslutad")
    assert r.status_code == 409, (r.status_code, r.text)
    assert r.json() == {"detail": "status kan bara gå ett steg i taget: "
                                  "inrapporterad → bedömd → avslutad"}, r.text
    # the refused PATCH left the row untouched
    assert _row(fx, fresh_skada)["status"] == "inrapporterad"


def test_backwards_and_same_word_409_backwards_message(fx):
    """FR-6 / E9: bedömd→inrapporterad (backwards) and every same-word no-op
    of the two open states answer 409 `status kan inte gå bakåt` — X→X is
    never a silent 200."""
    r = fx.create_skada({"anmald": "2026-03-04", "beskrivning": "Backlänkad"})
    sid = r.json()["id"]
    assert fx.patch_status(sid, "bedömd").status_code == 200

    r = fx.patch_status(sid, "inrapporterad")
    assert r.status_code == 409, (r.status_code, r.text)
    assert r.json() == {"detail": "status kan inte gå bakåt"}, r.text

    for word in ("inrapporterad", "bedömd"):
        rr = fx.create_skada({"anmald": "2026-03-05", "beskrivning": f"Samma {word}"})
        rid = rr.json()["id"]
        if word == "bedömd":
            assert fx.patch_status(rid, "bedömd").status_code == 200
        r = fx.patch_status(rid, word)
        assert r.status_code == 409, (word, r.status_code, r.text)
        assert r.json() == {"detail": "status kan inte gå bakåt"}, (word, r.text)


def test_avslutad_write_lock_and_word_validation(fx, fresh_skada):
    """FR-6 / E8 / E9 + check order: from avslutad to ANY word (incl.
    avslutad→avslutad) is 409 `skadan är avslutad och kan inte ändras`; the
    word check runs BEFORE the machine, so avslutad + a NON-word answers the
    422 word message, not the lock 409. Any word outside the three (case- and
    space-exact) → that 422 even from an open state; unknown id → 404 FIRST,
    whatever the word; a body without the key → framework 422 (detail list)."""
    assert fx.patch_status(fresh_skada, "bedömd").status_code == 200
    assert fx.patch_status(fresh_skada, "avslutad").status_code == 200
    for word in WORDS:
        r = fx.patch_status(fresh_skada, word)
        assert r.status_code == 409, (word, r.status_code, r.text)
        assert r.json() == {"detail": "skadan är avslutad och kan inte ändras"}, (word, r.text)
    # word check before machine: even the locked row answers the 422 for a non-word
    r = fx.patch_status(fresh_skada, "klar")
    assert r.status_code == 422, r.text
    assert r.json() == {"detail": "status måste vara inrapporterad, bedömd eller avslutad"}, r.text

    # open row + bogus words → the same 422 (case/space-exact machine words)
    r2 = fx.create_skada({"anmald": "2026-03-06", "beskrivning": "Ordbeg"})
    sid2 = r2.json()["id"]
    assert _row(fx, sid2)["status"] == "inrapporterad"
    for bogus in ("klar", "Inrapporterad", "avslutad ", ""):
        r = fx.patch_status(sid2, bogus)
        assert r.status_code == 422, (bogus, r.status_code, r.text)
        assert r.json() == {"detail": "status måste vara inrapporterad, bedömd eller avslutad"}, \
            (bogus, r.text)

    # unknown id 404 comes first, even with a bogus word
    r = fx.patch_status(fresh_skada + 9999, "klar")
    assert r.status_code == 404, (r.status_code, r.text)
    assert r.json() == {"detail": "skadan finns inte"}, r.text

    # a body without the status key → framework default 422 (detail list)
    r = fx.api.patch(f"/api/forsakringar/skador/{fresh_skada}/status", json={})
    assert r.status_code == 422, r.text
    assert isinstance(r.json()["detail"], list), r.text
