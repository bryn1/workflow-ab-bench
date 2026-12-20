"""FR-7 (edit/delete) — punkt PUT cannot touch beslut; delete is the pinned
correction path (Q8), allowed whatever the meeting status.

Covers acceptance #5: PUT re-validates with FR-6's ladder, can never set or
change `beslut` (a payload carrying the key leaves the row's decision
untouched), a scoped-mismatch (correct row, wrong meeting path) 404s, and
DELETE of a DECIDED punkt under an AVHOLDEN meeting succeeds and removes it
from both the list and överblivna — the delete + re-add fix leg (Q8).
"""
from conftest import detail

_MSG_PUNKT_404 = "punkten finns inte"
_MSG_RUBRIK = "rubrik får inte vara tom"
_MSG_ANSVARIG = "ansvarig måste vara en befintlig medlem"


def _decided_punkt(motes):
    """A punkt under an AVHOLDEN meeting already carrying beslut=godkänd."""
    mote = motes.create_mote("2026-02-10", "Extra stämma").json()
    punkt = motes.create_punkt(mote["id"], "Byte av porttelefon").json()
    assert motes.put_mote(mote["id"], "2026-02-10", "Extra stämma",
                          "avholden").status_code == 200
    dec = motes.beslut(mote["id"], punkt["id"], "godkänd")
    assert dec.status_code == 200, dec.text
    return mote, punkt


def test_c01_put_updates_fields_and_revalidates(motes):
    """Covers FR-7 (edit). PUT is a full-field update (rubrik required,
    ansvarig/forfallen same FR-6 ladder, same messages); validation failures
    leave the row untouched."""
    mote = motes.create_mote("2026-02-10", "Extra stämma").json()
    punkt = motes.create_punkt(mote["id"], "Gammal rubrik").json()

    upd = motes.put_punkt(mote["id"], punkt["id"], "Ny rubrik",
                         ansvarig="anna lindqvist", forfallen="2026-04-01")
    assert upd.status_code == 200, upd.text
    row = upd.json()
    assert row["rubrik"] == "Ny rubrik"
    assert row["ansvarig"] == "Anna Lindqvist"  # canonical, casefold-matched
    assert row["forfallen"] == "2026-04-01"
    assert row["beslut"] is None

    bad = motes.put_punkt(mote["id"], punkt["id"], "   ")
    assert bad.status_code == 422, bad.text
    assert detail(bad) == _MSG_RUBRIK, bad.text

    bad2 = motes.put_punkt(mote["id"], punkt["id"], "Hyfsad",
                           ansvarig="Någon Annan")
    assert bad2.status_code == 422, bad2.text
    assert detail(bad2) == _MSG_ANSVARIG, bad2.text

    # neither failure changed the stored row
    listed = {p["id"]: p for p in
              motes.list_punkter(mote["id"]).json()["items"]}[punkt["id"]]
    assert listed["rubrik"] == "Ny rubrik" and listed["ansvarig"] == "Anna Lindqvist"


def test_c02_put_never_touches_beslut(motes):
    """Covers FR-7 / Q8 / acceptance #5 — PUT cannot set or change `beslut`:
    a payload carrying the key (opposite value, extra field) leaves the row's
    decision untouched — decided stays decided, undecided stays null."""
    mote, punkt = _decided_punkt(motes)

    sneaky = motes.api.put(f"/api/motes/{mote['id']}/punkter/{punkt['id']}",
                           json={"rubrik": "Sneaky", "beslut": "förkastad"})
    assert sneaky.status_code == 200, sneaky.text
    assert sneaky.json()["beslut"] == "godkänd", sneaky.json()

    undecided_mote = motes.create_mote("2026-03-01", "Annat möte").json()
    undecided = motes.create_punkt(undecided_mote["id"], "Öppen").json()
    sneaky2 = motes.api.put(
        f"/api/motes/{undecided_mote['id']}/punkter/{undecided['id']}",
        json={"rubrik": "Öppen", "beslut": "godkänd"})
    assert sneaky2.status_code == 200, sneaky2.text
    assert sneaky2.json()["beslut"] is None, sneaky2.json()


def test_c03_scoped_mismatch_and_unknown_punkt_404(motes):
    """Covers FR-7 / acceptance #5-6 — the punkt must belong to the meeting
    in the PATH: a correct row under the WRONG meeting path and a fully
    unknown punkt id BOTH answer 404 "punkten finns inte" (for PUT and
    DELETE alike)."""
    a = motes.create_mote("2026-02-10", "Möte A").json()
    b = motes.create_mote("2026-03-10", "Möte B").json()
    punkt = motes.create_punkt(a["id"], "Hör till A").json()

    mismatch_put = motes.put_punkt(b["id"], punkt["id"], "Stöld försök")
    assert mismatch_put.status_code == 404, mismatch_put.text
    assert detail(mismatch_put) == _MSG_PUNKT_404, mismatch_put.text

    mismatch_del = motes.delete_punkt(b["id"], punkt["id"])
    assert mismatch_del.status_code == 404, mismatch_del.text
    assert detail(mismatch_del) == _MSG_PUNKT_404, mismatch_del.text

    unknown = motes.delete_punkt(a["id"], 999999)
    assert unknown.status_code == 404, unknown.text
    assert detail(unknown) == _MSG_PUNKT_404, unknown.text


def test_c04_delete_decided_punkt_is_the_fix_path(motes):
    """Covers FR-7 / Q8 / acceptance #5 — the pinned correction path for a
    wrongly decided point: DELETE answers 204 whatever the meeting status and
    even when DECIDED; the punkt disappears from the list AND from
    överblivna; the re-added punkt starts with beslut null and can be decided
    once, correctly."""
    mote, punkt = _decided_punkt(motes)

    # NOTE-2 repair (screen T09): the DECIDED punkt can never SHOW in
    # överblivna (selection is beslut IS NULL), so its absence there is the
    # vacuous half of acceptance #5's own wording. The leg is made
    # non-vacuously load-bearing: an OPEN punkt of an earlier meeting IS
    # listed before the delete and must STILL be listed after it — deleting
    # the decided row may neither vanish open leftovers nor disturb them.
    open_mote = motes.create_mote("2026-01-01", "Äldre öppet möte").json()
    open_punkt = motes.create_punkt(open_mote["id"], "Öppen kvar").json()
    assert [p["id"] for p in
            motes.overblivna(as_of="2026-06-01").json()["punkter"]] == \
        [open_punkt["id"]]

    dele = motes.delete_punkt(mote["id"], punkt["id"])
    assert dele.status_code == 204, dele.text
    assert not dele.text.strip(), repr(dele.text)  # DELETE success = empty body (§C-5)

    assert motes.list_punkter(mote["id"]).json()["items"] == []
    ov = motes.overblivna(as_of="2026-06-01").json()
    assert all(p["id"] != punkt["id"] for p in ov["punkter"]), ov
    assert [p["id"] for p in ov["punkter"]] == [open_punkt["id"]], (
        "NOTE-2: the open leftover must survive the unrelated decided-punkt "
        "delete — the load-bearing half of this leg")

    # re-add: fresh row, beslut null (Q8 fix path), decidable once more.
    fixed = motes.create_punkt(mote["id"], "Byte av porttelefon (korr.)",
                               ansvarig="Erik Nilsson").json()
    assert fixed["beslut"] is None, fixed
    redone = motes.beslut(mote["id"], fixed["id"], "förkastad")
    assert redone.status_code == 200, redone.text
    assert redone.json()["beslut"] == "förkastad"
