"""FR-1/FR-4 — GET /api/arenden: fresh-seed emptiness, row shape, id-order,
AND-combined filters with the pinned 400 lane for enum filters and the never-
error lane for the free-text ansvarig filter.

Expectations from spec.md FR-1/FR-4 + acceptance rows 1 and 11 + E6 + Q3/Q4.
"""
from conftest import ARENDE_KEYS


def test_fr1_fresh_seed_empty_and_collection_row_shape(arenden, mk):
    """Covers FR-1 (seed gains NO arende rows) + acceptance #1 + FR-4/Q3 row
    shape: fresh seed GET -> 200 {"items": []}; created collection rows carry
    EXACTLY the nine column keys — no transitions key in the list (Q3)."""
    r = arenden.list()
    assert r.status_code == 200, (r.status_code, r.text[:300])
    assert r.json() == {"items": []}
    made = [mk(rubrik=f"Formtest {i}", typ="fel") for i in range(3)]
    r2 = arenden.list()
    assert r2.status_code == 200
    items = r2.json()["items"]
    assert len(items) == 3
    for row in items:
        assert set(row.keys()) == ARENDE_KEYS, (
            "Q3/FR-4: collection rows carry exactly the nine column keys, no "
            "transitions key; got %r" % sorted(row.keys()))
    assert [row["id"] for row in items] == [m["id"] for m in made], (
        "FR-4: rows in id ascending (the app's roster idiom)")


def test_fr4_filters_and_intersection(arenden, mk, to_status):
    """Covers FR-4 / acceptance #11 first leg: status+typ+ansvarig are ANDed —
    only the intersection is returned."""
    a = mk(rubrik="A rätt trippel", typ="fel", ansvarig="Anna Lindqvist")
    mk(rubrik="B fel typ", typ="önskemål", ansvarig="Anna Lindqvist")
    c = mk(rubrik="C fel ansvarig", typ="fel", ansvarig="Erik Nilsson")
    d = mk(rubrik="D fel status", typ="fel", ansvarig="Anna Lindqvist")
    to_status(d["id"], "under-arbete")                     # D: moved off öppen
    r = arenden.list(status="öppen", typ="fel", ansvarig="Anna Lindqvist")
    assert r.status_code == 200, r.text[:300]
    assert [i["id"] for i in r.json()["items"]] == [a["id"]], (
        "AND semantics: exactly the intersection, id order; got %r" % r.json())
    # pairwise legs — D (moved) stays out of every öppen leg; C stays in the
    # status+typ leg (it only fails the ansvarig criterion) — AND semantics.
    r2 = arenden.list(status="öppen", typ="fel")
    assert [i["id"] for i in r2.json()["items"]] == [a["id"], c["id"]], (
        "AND with two filters: [A, C] (D moved, B wrong typ); got %r" % r2.json())
    r3 = arenden.list(typ="fel")
    assert sorted(i["id"] for i in r3.json()["items"]) == sorted(
        [a["id"], c["id"], d["id"]]), "all three fel rows, single-filter lane"


def test_fr4_enum_filters_400_pinned_strings(arenden):
    """Covers FR-4 / acceptance #11 / Q4's deliberate 400 lane: a status word
    outside the four -> 400 {"detail":"okänt status"}; a typ word outside the
    three -> 400 {"detail":"okänd typ"} (byte-mirrors "okänd kategori"). Both
    WHOLE-body byte-exact."""
    r = arenden.list(status="garde")
    assert r.status_code == 400, (r.status_code, r.text[:300])
    assert r.json() == {"detail": "okänt status"}
    r2 = arenden.list(typ="garde")
    assert r2.status_code == 400, (r2.status_code, r2.text[:300])
    assert r2.json() == {"detail": "okänd typ"}
    # the four status words / three typ words are enum members: no 400.
    for s in ("öppen", "under-arbete", "åtgärdat", "avslutad"):
        assert arenden.list(status=s).status_code == 200, s
    for t in ("fel", "anmälning", "önskemål"):
        assert arenden.list(typ=t).status_code == 200, t


def test_fr4_ansvarig_filter_exact_never_errors(arenden, mk):
    """Covers FR-4 / acceptance #11 / E6: the free-text ansvarig filter is
    EXACT against the stored string — a lowercase variant legitimately finds
    nobody (200 {"items": []}, NOT an error); matching value finds the row."""
    mk(rubrik="Exakt filter", typ="fel", ansvarig="Anna Lindqvist")
    r = arenden.list(ansvarig="anna lindqvist")
    assert r.status_code == 200, (r.status_code, r.text[:300])
    assert r.json() == {"items": []}, (
        "E6: exact-match semantics can legitimately return zero rows")
    r2 = arenden.list(ansvarig="Anna Lindqvist")
    assert r2.status_code == 200
    assert [i["rubrik"] for i in r2.json()["items"]] == ["Exakt filter"]


def test_fr4_empty_filter_values_ignored(arenden, mk):
    """Covers FR-4 (if manad: truthiness idiom) / acceptance #11 last leg: an
    ABSENT or EMPTY-STRING filter value is ignored — ?status= must not 400 nor
    filter to nothing."""
    made = mk(rubrik="Tomfilter", typ="fel")
    r = arenden.list(**{"status": "", "typ": "", "ansvarig": ""})
    assert r.status_code == 200, (r.status_code, r.text[:300])
    assert [i["id"] for i in r.json()["items"]] == [made["id"]], (
        "empty-string filters are ignored, not treated as enum violations "
        "or as a match-'' filter")
