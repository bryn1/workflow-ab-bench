"""FR-5 / FR-8 / FR-9 / E1–E3 / E8 — THE business rule: POST
/api/arenden/{aid}/status, the only status writer, strictly forward.

The six legal arrows (skips included, E1/FR-9), every illegal arrow of FR-8's
two NO rows (6 reverse + 4 self = 10) answering the ONE byte-pinned 409
string, the transition-log row the success writes, and the two validation
orders of E8 (bad BODY -> 422 even for an unknown id; valid body + unknown id
-> 404).
"""
import datetime

from conftest import ILLEGAL_ARROWS, LEGAL_ARROWS, RANK, TRANSITION_KEYS

MSG_409 = {"detail": "status kan bara bytas framåt"}


def test_fr8_six_legal_arrows_all_forward_moves(arenden, mk):
    """Covers FR-8's pinned YES rows / E1: EXACTLY the six arrows are legal —
    each 200 with the detail object updated; skips record the path ACTUALLY
    taken, not a canonical one (Q5)."""
    # Fresh ärende per arrow; two-step sources get their one legal lead-in.
    def lead(till):  # reach a non-öppen source state by one legal skip
        row = mk(rubrik=f"lead {till}", typ="fel")
        if till != "öppen":
            r = arenden.status(row["id"], {"till": till, "av": "Styrelsen"})
            assert r.status_code == 200, (till, r.status_code, r.text[:300])
            row = r.json()
        return row

    for fran, till in LEGAL_ARROWS:
        src = mk(rubrik=f"{fran}->{till}", typ="fel") if fran == "öppen" else lead(fran)
        assert src["status"] == fran, src
        r = arenden.status(src["id"], {"till": till, "av": "Testar'n"})
        assert r.status_code == 200, (fran, till, r.status_code, r.text[:400])
        body = r.json()
        assert body["status"] == till
        last = body["transitions"][-1]
        assert last["fran"] == fran and last["till"] == till, (fran, till, last)


def test_fr9_worked_example_end_to_end(arenden, mk, to_status):
    """Covers FR-9 (pinned worked example) + acceptance #6 chain + acceptance
    #9's delete-after-path: skip to åtgärdat is LEGAL (200), the reverse move
    409s, delete-before-avslutad 409s, then avslutad lands the two-row
    öppen→åtgärdat→avslutad chain and DELETE answers 204; the id 404s after."""
    row = mk(rubrik="Fukt i trapphus 2", typ="fel", enhet="2/3",
             ansvarig="Erik Nilsson", prioritet="hög", forefallodatum="2026-02-10")
    assert row["status"] == "öppen" and row["transitions"] == []
    aid = row["id"]

    step1 = to_status(aid, "åtgärdat", av="Erik Nilsson")   # E1: skip is legal
    assert step1["status"] == "åtgärdat"
    assert len(step1["transitions"]) == 1

    r_back = arenden.status(aid, {"till": "under-arbete", "av": "Erik Nilsson"})
    assert r_back.status_code == 409 and r_back.json() == MSG_409, r_back.text[:300]

    r_del = arenden.delete(aid)
    assert r_del.status_code == 409, r_del.status_code
    assert r_del.json() == {"detail": "ärendet kan bara raderas när det är avslutat"}

    step2 = to_status(aid, "avslutad", av="Styrelsen")
    chain = [(t["fran"], t["till"]) for t in step2["transitions"]]
    assert chain == [("öppen", "åtgärdat"), ("åtgärdat", "avslutad")], chain
    assert step2["transitions"][0]["av"] == "Erik Nilsson"
    assert step2["transitions"][1]["av"] == "Styrelsen"

    assert arenden.delete(aid).status_code == 204
    r404 = arenden.detail(aid)
    assert r404.status_code == 404
    assert r404.json() == {"detail": "ärende finns inte"}


def test_fr5_transition_row_datum_server_today_and_av_verbatim(arenden, mk):
    """Covers FR-5 success shape + acceptance #6 + Q8/Q9: the success writes
    exactly ONE transition row {id,arende_id,datum,fran,till,av}; datum is the
    SERVER's current date == datetime.date.today().isoformat() with no client
    override (client-supplied "datum" keys in the body are ignored, Q9); `av`
    is free text stored VERBATIM — no folding, no trimming (Q8), and is NOT a
    membership check (an external firm name passes)."""
    row = mk(rubrik="Loggrad", typ="fel")
    aid = row["id"]
    av = "  Externa Rörmästaren AB  "          # padding + åÄ are verbatim pins
    r = arenden.status(aid, {"till": "under-arbete", "av": av, "datum": "1999-01-01"})
    assert r.status_code == 200, (r.status_code, r.text[:400])
    trs = r.json()["transitions"]
    assert len(trs) == 1, trs
    t = trs[0]
    assert set(t.keys()) == TRANSITION_KEYS, sorted(t.keys())
    assert t["arende_id"] == aid
    assert t["datum"] == datetime.date.today().isoformat(), (
        "Q9: datum is the server's clock; got %r" % t["datum"])
    assert t["fran"] == "öppen" and t["till"] == "under-arbete"
    assert t["av"] == av, (t["av"], av)   # verbatim: no strip, no case fold


def test_fr8_every_illegal_arrow_409_one_string_never_logs(arenden, mk, to_status):
    """Covers FR-8's two NO rows / acceptance #7 / E2 / E3: EVERY reverse,
    same-status and out-of-terminal arrow answers 409 with the ONE byte-pinned
    string {"detail":"status kan bara bytas framåt"}, and a refused move
    writes NO log row and changes NO status (E2's no-op ban)."""
    assert len(ILLEGAL_ARROWS) == 10  # 6 reverse + 4 self — pin the enumeration
    for fran, till in ILLEGAL_ARROWS:
        row = mk(rubrik=f"illegal {fran}->{till}", typ="fel")
        aid = row["id"]
        if fran != "öppen":
            to_status(aid, fran)               # legal one-skip lead-in
        before = arenden.detail(aid).json()
        assert before["status"] == fran
        r = arenden.status(aid, {"till": till, "av": "Styrelsen"})
        assert r.status_code == 409, (fran, till, r.status_code, r.text[:300])
        assert r.json() == MSG_409, (fran, till, r.text[:300])
        after = arenden.detail(aid).json()
        assert after["status"] == fran, (fran, till, "status moved on a 409!")
        assert after["transitions"] == before["transitions"], (
            "E2: a refused move must never write a transition row")


def test_e8_validation_order_and_body_shape_lanes(arenden, mk):
    """Covers FR-5 + E8 + acceptance #8: framework-before-handler order is
    contract — a malformed BODY answers 422 (pydantic detail list) even for a
    NON-EXISTENT id and for an existing one; a VALID body for an unknown id
    answers 404 {"detail":"ärende finns inte"}. Body lanes: unknown `till`
    word, missing `till`, missing `av`, empty `av` (min_length=1) all 422.
    Path lane: a non-int `aid` on THIS route is a 422 too (FR-5 table row 3,
    FastAPI path typing — the GET-detail/DELETE non-int rows' sibling)."""
    unknown = 999999
    # FR-5 row: `aid` not an int -> 422 (path typing, as today). An
    # implementation that types the status route's id as str answers 404/405
    # here instead of 422 — an otherwise unwatched lane.
    r_path = arenden.status("int-e-int", {"till": "åtgärdat", "av": "x"})
    assert r_path.status_code == 422, (r_path.status_code, r_path.text[:300])
    assert isinstance(r_path.json()["detail"], list), r_path.text[:300]
    # valid body + unknown id -> 404
    r = arenden.status(unknown, {"till": "åtgärdat", "av": "x"})
    assert r.status_code == 404, (r.status_code, r.text[:300])
    assert r.json() == {"detail": "ärende finns inte"}
    # malformed body + the SAME unknown id -> 422 (body first, E8)
    for bad in ({"till": "klart", "av": "x"},      # till outside the 4 words
                {"av": "x"},                        # till saknas
                {"till": "åtgärdat"},               # av saknas
                {"till": "åtgärdat", "av": ""}):    # av tom (min_length=1)
        r2 = arenden.status(unknown, bad)
        assert r2.status_code == 422, (bad, r2.status_code, r2.text[:300])
        assert isinstance(r2.json()["detail"], list), (bad, r2.text[:300])
    # malformed body on a LIVE id is still a body-lane 422, never a 409/404.
    live = mk(rubrik="Legitimen", typ="fel")
    r3 = arenden.status(live["id"], {"till": "ledsen", "av": "x"})
    assert r3.status_code == 422, (r3.status_code, r3.text[:300])
    # "avslutad" is a valid till word (not a body violation) — its ILLEGALITY
    # from a lower state is the 409 lane (tested in FR-8's arrows leg).
    assert RANK["avslutad"] == 4
