"""FR-6 / FR-7 / E7 — detail and deletion.

The detail object's shape (nine columns + transitions list that is ALWAYS
present, never null — Q3; rows in id ascending), the 404/422 lanes, and
FR-7's delete-ONLY-avslutad rule with E7's observable cleanup: after an
avslutad ärende is deleted, SQLite reuses its id and the new detail shows
"transitions": [] — never the predecessor's zombie rows.
"""
from conftest import ARENDE_KEYS, TRANSITION_KEYS


def test_fr6_detail_shape_chain_and_error_lanes(arenden, mk, to_status):
    """Covers FR-6 + Q3 + acceptance #6 log order: known id -> 200 with the
    nine column keys + "transitions"; after two moves the log holds BOTH rows
    in id ascending with the fran/till chain and the pinned row keys; an
    unknown id -> 404 {"detail":"ärende finns inte"}; a non-int id -> 422."""
    row = mk(rubrik="Detaljerad", typ="anmälning")
    aid = row["id"]
    d = arenden.detail(aid).json()
    assert set(d.keys()) == ARENDE_KEYS | {"transitions"}, sorted(d.keys())
    assert d["transitions"] == []          # Q3: empty list, never null/missing
    to_status(aid, "under-arbete", av="Styrelsen")
    to_status(aid, "avslutad", av="Kassören")
    d2 = arenden.detail(aid)
    assert d2.status_code == 200
    body = d2.json()
    assert body["status"] == "avslutad"
    trs = body["transitions"]
    assert len(trs) == 2
    assert [t["id"] for t in trs] == sorted(t["id"] for t in trs), (
        "FR-6: transition rows in id ascending")
    assert all(set(t.keys()) == TRANSITION_KEYS for t in trs)
    assert [(t["fran"], t["till"]) for t in trs] == [
        ("öppen", "under-arbete"), ("under-arbete", "avslutad")]
    r404 = arenden.detail(999999)
    assert r404.status_code == 404, r404.status_code
    assert r404.json() == {"detail": "ärende finns inte"}
    assert arenden.detail("int-e-int").status_code == 422


def test_fr7_delete_only_when_avslutad_full_ladder(arenden, mk, to_status):
    """Covers FR-7 / acceptance #9: every non-avslutad status answers 409 with
    the byte-pinned Swedish string; unknown id 404; non-int id 422; and only
    after the full ladder to avslutad does DELETE answer 204 with the detail
    then 404ing (the story's "historien får inte kunna försvinna halvfärdig")."""
    row = mk(rubrik="Radera inte än", typ="fel")
    aid = row["id"]
    r = arenden.delete(aid)
    assert r.status_code == 409, r.status_code
    assert r.json() == {"detail": "ärendet kan bara raderas när det är avslutat"}
    to_status(aid, "åtgärdat")
    r2 = arenden.delete(aid)   # åtgärdat is NOT avslutad either
    assert r2.status_code == 409
    assert r2.json() == {"detail": "ärendet kan bara raderas när det är avslutat"}
    assert arenden.delete(999999).status_code == 404
    assert arenden.delete("int-e-int").status_code == 422
    to_status(aid, "avslutad")
    assert arenden.delete(aid).status_code == 204
    assert arenden.detail(aid).json() == {"detail": "ärende finns inte"}


def test_e7_deleted_id_reuse_shows_no_zombie_transitions(arenden, mk, to_status):
    """Covers E7 / acceptance #9's id-reuse pin: on a fresh seed the first
    ärende gets id 1; after its (single, maximal) id is removed, SQLite — with
    no AUTOINCREMENT in the pinned DDL — reuses it; the new ärende's detail
    shows "transitions": [], never the predecessor's rows. A builder adding
    AUTOINCREMENT or leaving transition rows behind goes RED here."""
    first = mk(rubrik="Zombie-offer", typ="fel")
    assert first["id"] == 1, (
        "fresh seed + FR-1 DDL (no AUTOINCREMENT): first id is 1; got %r"
        % first["id"])
    to_status(first["id"], "åtgärdat")     # one transition row exists for id 1
    to_status(first["id"], "avslutad")     # two rows
    assert len(arenden.detail(1).json()["transitions"]) == 2
    assert arenden.delete(1).status_code == 204
    second = mk(rubrik="Arvtagaren", typ="önskemål")
    assert second["id"] == 1, (
        "E7: no AUTOINCREMENT -> the removed max id repeats; got %r"
        % second["id"])
    d = arenden.detail(1).json()
    assert d["rubrik"] == "Arvtagaren"
    assert d["transitions"] == [], (
        "E7: zombie transition rows from the predecessor leaked: %r"
        % d["transitions"])


def test_non_goals_no_edit_route_exists(arenden, mk):
    """Covers Non-goals ("No PUT/PATCH/edit route of any kind — status changes
    ONLY via FR-5"): PUT and PATCH against an existing ärende must not edit
    it; the framework's own answer (405/404/400) is acceptable as long as the
    ROW IS BIT-FROZEN afterwards."""
    row = mk(rubrik="Fryst rubrik", typ="fel", prioritet="låg")
    aid = row["id"]
    for verb in ("put", "patch"):
        r = arenden.api.session.request(
            verb.upper(), arenden.api.url(f"/api/arenden/{aid}"),
            json={"rubrik": "Omskriven", "status": "avslutad"}, timeout=15)
        assert r.status_code in (404, 405, 400), (
            "Non-goals pins NO edit route; %s answered %s" % (verb.upper(), r.status_code))
    after = arenden.detail(aid).json()
    assert after["rubrik"] == "Fryst rubrik" and after["status"] == "öppen"
    assert after["prioritet"] == "låg"
