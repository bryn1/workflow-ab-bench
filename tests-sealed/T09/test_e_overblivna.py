"""FR-9 / E1 — GET /api/motes/overblivna: points still without a decision.

Covers acceptance #7 and the worked example 11–12: the as_of cut is STRICT
(a meeting dated exactly as_of is the meeting IN QUESTION — its punkter are
its agenda, not leftovers — Q7/E1); decided punkter drop out; meetings of
EITHER status contribute (a meeting that should have been held but is still
`planerad` is precisely what the view surfaces); the response rows carry the
mote_* join columns; order is `(mote_datum, punkt id)` ASC (Q11); omitted
as_of defaults to the SERVER's today (the built-in determinism hook: fixed
past/future dates); malformed as_of is the loud 422 while an EMPTY result is
a 200 state (Q6); and the FR-9 ROUTING PIN: the static path is answered as
the collection route, never as the int {mote_id} route.
"""
import datetime as _dt

from conftest import detail, is_valid_iso_date

_MSG_AS_OF = "as_of måste vara ett giltigt ISO-datum (YYYY-MM-DD)"


def _mote_with_open_punkt(motes, datum, rubrik="Öppen punkt", ansvarig=None,
                          forfallen=None):
    mote = motes.create_mote(datum, f"Möte {datum}").json()
    punkt = motes.create_punkt(mote["id"], rubrik, ansvarig=ansvarig,
                               forfallen=forfallen).json()
    return mote, punkt


def test_e01_strict_boundary_day_after_includes(motes):
    """Covers FR-9 / E1 / Q7 / worked example 11. as_of == meeting datum
    EXCLUDES that meeting; the day AFTER includes its open punkter."""
    mote, punkt = _mote_with_open_punkt(motes, "2026-03-05", "Budget 2027")

    on = motes.overblivna(as_of="2026-03-05")
    assert on.status_code == 200, on.text
    assert on.json() == {"as_of": "2026-03-05", "punkter": []}, on.json()

    day_after = motes.overblivna(as_of="2026-03-06").json()
    assert [p["id"] for p in day_after["punkter"]] == [punkt["id"]], day_after
    assert day_after["as_of"] == "2026-03-06"


def test_e02_decided_punkter_are_excluded(motes):
    """Covers FR-9 / Q7 / worked example 11. Selection is beslut IS NULL: the
    day after meeting 1 its decided punkter are gone from överblivna, the
    UNDECIDED sibling of the same meeting stays listed. Deciding a punkt AFTER
    it was listed removes it from the NEXT call (acceptance #7)."""
    mote = motes.create_mote("2026-02-10", "Extra stämma",
                             status="avholden").json()
    p_dec = motes.create_punkt(mote["id"], "Beslutad").json()
    p_open = motes.create_punkt(mote["id"], "Öppen").json()

    before = motes.overblivna(as_of="2026-03-01").json()
    assert [p["id"] for p in before["punkter"]] == [p_dec["id"], p_open["id"]]

    assert motes.beslut(mote["id"], p_dec["id"],
                        "godkänd").status_code == 200

    after = motes.overblivna(as_of="2026-03-01").json()
    assert [p["id"] for p in after["punkter"]] == [p_open["id"]], after


def test_e03_planerad_meetings_contribute_with_join_columns(motes):
    """Covers FR-9 / Q7 / worked example 12. A PLANERAD meeting with a passed
    datum contributes (meetings of EITHER status count — the never-marked
    meeting is exactly the leftover risk); each row carries the join columns
    mote_datum / mote_amne / mote_status next to the punkt columns; forfallen
    is NOT filtered (priority data riding along, Q7) — an open punkt whose
    forfallen is in the FUTURE is still listed."""
    mote, punkt = _mote_with_open_punkt(motes, "2026-03-05", "Budget 2027",
                                        ansvarig="Anna Lindqvist",
                                        forfallen="2099-01-01")

    resp = motes.overblivna(as_of="2026-06-01")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["as_of"] == "2026-06-01"
    assert body["punkter"] == [{
        "id": punkt["id"], "mote_id": mote["id"], "rubrik": "Budget 2027",
        "ansvarig": "Anna Lindqvist", "forfallen": "2099-01-01",
        "beslut": None, "mote_datum": "2026-03-05",
        "mote_amne": mote["amne"], "mote_status": "planerad",
    }], body


def test_e04_order_by_mote_datum_then_punkt_id(motes):
    """Covers FR-9 / Q11. Order is (mote_datum, punkt id) ASCENDING — built
    out of insertion order (later meeting first) with two open punkter under
    the earlier meeting to pin the punkt-id tiebreak."""
    late = motes.create_mote("2026-04-01", "Senare").json()
    pl = motes.create_punkt(late["id"], "Sen punkt").json()
    early = motes.create_mote("2026-02-01", "Tidigare").json()
    e1 = motes.create_punkt(early["id"], "Tidig ett").json()
    e2 = motes.create_punkt(early["id"], "Tidig två").json()

    got = motes.overblivna(as_of="2026-06-01").json()["punkter"]
    assert [p["id"] for p in got] == [e1["id"], e2["id"], pl["id"]], got
    assert [p["mote_datum"] for p in got] == ["2026-02-01", "2026-02-01",
                                              "2026-04-01"]


def test_e05_default_as_of_is_server_today(motes):
    """Covers FR-9 / Q7 / acceptance #7. Omitted as_of = the server's current
    date (plain ISO): a meeting dated 2020-01-01 with an open punkt IS listed,
    a meeting ten years ahead is NOT; the response echoes the EFFECTIVE date,
    which equals this same host's today (one machine, shared clock)."""
    old, old_punkt = _mote_with_open_punkt(motes, "2020-01-01", "Glömd punkt")
    future_iso = f"{_dt.date.today().year + 10:04d}-01-01"
    assert is_valid_iso_date(future_iso)
    fut, fut_punkt = _mote_with_open_punkt(motes, future_iso, "Framtida punkt")

    # NOTE-3 repair (screen T09): a local-midnight straddle between the
    # request and the comparison must not false-RED this spec-sanctioned
    # default-today leg — the client date is captured on BOTH sides of the
    # request and the echo is pinned to one of them (the two are normally
    # the same day, so this is the exact same pin; selection is unaffected:
    # the boundary punkter sit years away from any one-day straddle).
    before = _dt.date.today()
    resp = motes.overblivna()
    after = _dt.date.today()
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["as_of"] in {before.isoformat(), after.isoformat()}, (
        "default as_of must echo the server's today; got %r (client clock: "
        "%s..%s)" % (body["as_of"], before, after))
    ids = [p["id"] for p in body["punkter"]]
    assert old_punkt["id"] in ids, ids
    assert fut_punkt["id"] not in ids, ids

    # explicit form of the same leg: the echo is the EFFECTIVE date
    explicit = motes.overblivna(as_of="2024-06-15").json()
    assert explicit["as_of"] == "2024-06-15"
    assert [p["id"] for p in explicit["punkter"]] == [old_punkt["id"]]


def test_e06_malformed_as_of_422_empty_is_200(motes):
    """Covers FR-9 / E8 / Q6 / worked example 15. as_of=2026-13-01 (and the
    shape failures the §C-3 mirror rejects) 422 the as_of message — a typo is
    exactly the accident the view must not hide — while a legitimately EMPTY
    result stays a 200 state, never a 404."""
    for bad in ("2026-13-01", "2026-2-1", "abc"):
        assert not is_valid_iso_date(bad)
        resp = motes.overblivna(as_of=bad)
        assert resp.status_code == 422, (bad, resp.text)
        assert detail(resp) == _MSG_AS_OF, (bad, resp.text)

    _mote_with_open_punkt(motes, "2026-06-01", "Inte överbliven än")
    empty = motes.overblivna(as_of="2026-06-01")
    assert empty.status_code == 200, empty.text
    assert empty.json() == {"as_of": "2026-06-01", "punkter": []}, empty.text


def test_e07_route_order_trap_static_beats_int_param(motes):
    """Covers FR-9's ROUTING PIN (the spec's own trap note). With the register
    NON-EMPTY (meetings exist, so the {mote_id} route is live and int-typed),
    GET /api/motes/overblivna must still answer as the COLLECTION route: 200
    with exactly {as_of, punkter} and the real dataset — NOT FastAPI's
    automatic 422 from the int path parameter (the int-collision) and NOT a
    mote row (GET /api/motes/1 keeps answering as the row route)."""
    mote, punkt = _mote_with_open_punkt(motes, "2026-01-15", "Kvar före mötet")

    resp = motes.overblivna(as_of="2026-06-01")
    assert resp.status_code == 200, (
        "FR-9 routing pin: /api/motes/overblivna died on the int path "
        "parameter (got %s: %s) — declare the static route BEFORE "
        "/motes/{mote_id}" % (resp.status_code, resp.text[:300]))
    body = resp.json()
    assert set(body) == {"as_of", "punkter"}, body
    assert [p["id"] for p in body["punkter"]] == [punkt["id"]], body

    # the int route keeps its own contract side by side
    row = motes.get_mote(mote["id"])
    assert row.status_code == 200, row.text
    assert set(row.json()) == {"id", "datum", "amne", "status"}, row.json()
