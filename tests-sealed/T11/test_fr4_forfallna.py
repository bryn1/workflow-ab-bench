"""FR-4 — GET /api/arenden/förfallna: the as_of-parameterized overdue view.

The strict boundary (E4/Q6: an ärende ON its förfallodatum is NOT yet
förfallen; the next ISO day is), the never-listed rows (E5 null date, Q7
avslutad), the (forefallodatum, id) ordering, the byte-pinned 422 msg for a
malformed as_of, and the route-order implementation pin.
"""
import datetime

from conftest import ARENDE_KEYS, _msg_pinned

ASOF_MSG = "as_of måste vara ett giltigt ISO-datum (YYYY-MM-DD)"


def test_forfallna_strict_boundary_and_roster_and_order(arenden, mk, to_status):
    """Covers acceptance #10 rows 1–2 + E4/E5/Q6/Q7 + FR-4 ordering:
    A (due 2026-02-10, öppen) is ABSENT at as_of=2026-02-10 (strictly after —
    string-compare `<=` semantics, the app's own date discipline) and PRESENT
    at 2026-02-11; B (null date) and C (avslutad with a past date) never
    appear; rows come (forefallodatum, id) ascending."""
    a = mk(rubrik="A gränsfall", typ="fel", forefallodatum="2026-02-10")
    mk(rubrik="B utan datum", typ="fel")                       # E5: null date
    c = mk(rubrik="C avslutad", typ="fel", forefallodatum="2026-01-05")
    to_status(c["id"], "avslutad")                             # Q7: closed
    e = mk(rubrik="E tidigast", typ="fel", forefallodatum="2026-01-10")
    d = mk(rubrik="E senare datum", typ="fel", forefallodatum="2026-01-20")

    r = arenden.forfallna(**{"as_of": "2026-02-10"})
    assert r.status_code == 200, (r.status_code, r.text[:300])
    ids = [i["id"] for i in r.json()["items"]]
    assert a["id"] not in ids, (
        "E4/Q6: an ärende ON its förfallodatum is NOT förfallen; got %r" % ids)
    assert ids == [e["id"], d["id"]], (
        "earlier due rows present in (forefallodatum, id) order; got %r" % ids)

    r2 = arenden.forfallna(**{"as_of": "2026-02-11"})
    assert r2.status_code == 200
    ids2 = [i["id"] for i in r2.json()["items"]]
    assert ids2 == [e["id"], d["id"], a["id"]], (
        "one ISO day later A appears; B (null) and C (avslutad) never do; "
        "ORDER BY forefallodatum,id; got %r" % ids2)
    # collection row shape also holds here (FR-4: same light SELECT * rows)
    for row in r2.json()["items"]:
        assert set(row.keys()) == ARENDE_KEYS, sorted(row.keys())


def test_forfallna_default_as_of_boundary(arenden, mk):
    """Covers FR-4 default as_of (the server's current date) via the spec's
    seed-independent helper: rows dated yesterday / today / tomorrow against
    datetime.date.today() — the same clock the server reads (§Data: no clock
    patching, as_of is the determinism hook; the default leg needs today's
    date read from the client clock)."""
    today = datetime.date.today()
    y = (today - datetime.timedelta(days=1)).isoformat()
    t = today.isoformat()
    tm = (today + datetime.timedelta(days=1)).isoformat()
    yesterday = mk(rubrik="Igår förfallen", typ="fel", forefallodatum=y)
    mk(rubrik="Idag ännu inte", typ="fel", forefallodatum=t)   # E4 on the day
    mk(rubrik="Imorgon inte", typ="fel", forefallodatum=tm)
    r = arenden.forfallna()                                    # default as_of
    assert r.status_code == 200, (r.status_code, r.text[:300])
    assert [i["id"] for i in r.json()["items"]] == [yesterday["id"]], (
        "default as_of = server date: only strictly-past due dates; got %r"
        % r.json())


def test_forfallna_as_of_invalid_422_msg_pinned(arenden):
    """Covers acceptance #10 last row / FR-4: a malformed as_of answers 422
    whose detail msg is byte-pinned "as_of måste vara ett giltigt ISO-datum
    (YYYY-MM-DD)" — the same validator lane (422 detail LIST) as body shape,
    distinct from the 400 enum-filter lane (Q4)."""
    for bad in ("2026-02-31", "2026-13-01", "31-02-2026", "hej", "2026"):
        r = arenden.forfallna(**{"as_of": bad})
        assert r.status_code == 422, (bad, r.status_code, r.text[:300])
        assert _msg_pinned(r, ASOF_MSG), (bad, r.text[:400])


def test_forfallna_route_declared_before_id_and_never_422_on_path(arenden):
    """Covers the FR-4 IMPLEMENTATION PIN: the förfallna route is declared
    BEFORE /api/arenden/{aid} and aid stays int — observable consequence: GET
    of the förfallna path (both raw and percent-encoded forms the suite uses)
    never 422s on its path segment; it answers with the FR-4 table."""
    r = arenden.forfallna()
    assert r.status_code == 200, (r.status_code, r.text[:300])
    assert isinstance(r.json()["items"], list)
    r2 = arenden.api.get("/api/arenden/f%C3%B6rfallna")   # %-encoded form
    assert r2.status_code == 200, (r2.status_code, r2.text[:300])
    assert isinstance(r2.json()["items"], list)
