"""The spec §Data worked example: full 22-step replay (A-3) and the resulting
id lifecycle (A-16/E7). Every pinned status, body and error copy of steps
1–22 is asserted by the shared `replay` helper — the midnight probe, the
refund ladder, the cross-day refusal and the five validation flips (X1–X5).
Covers FR-5, FR-6, FR-7, FR-9, FR-10, FR-11, FR-12, FR-13, FR-14, FR-15,
A-3, A-16, E2, E3, E5, E6, E7."""

from conftest import assert_kvitto_row, replay

WORKED_ROWS_1_11 = [
    {"id": 1, "typ": "försäljning", "belopp_ore": 25050, "betalning": "kort", "ts": "2026-03-09T09:00:05"},
    {"id": 2, "typ": "försäljning", "belopp_ore": 10000, "betalning": "kontant", "ts": "2026-03-09T10:12:00"},
    {"id": 3, "typ": "försäljning", "belopp_ore": 999, "betalning": "swish", "ts": "2026-03-09T11:30:00"},
    {"id": 4, "typ": "försäljning", "belopp_ore": 4575, "betalning": "kontant", "ts": "2026-03-10T00:00:00"},
    {"id": 5, "typ": "retur", "belopp_ore": 4575, "betalning": "kontant", "ts": "2026-03-10T00:06:00"},
    {"id": 6, "typ": "försäljning", "belopp_ore": 5000, "betalning": "kort", "ts": "2026-03-10T08:00:00"},
    {"id": 7, "typ": "retur", "belopp_ore": 2000, "betalning": "kort", "ts": "2026-03-10T09:00:00"},
    {"id": 8, "typ": "retur", "belopp_ore": 3000, "betalning": "kort", "ts": "2026-03-10T10:01:00"},
    {"id": 9, "typ": "försäljning", "belopp_ore": 1, "betalning": "kontant", "ts": "2026-03-10T23:59:59"},
    {"id": 10, "typ": "försäljning", "belopp_ore": 500, "betalning": "kontant", "ts": "2026-03-11T08:30:00"},
    {"id": 11, "typ": "retur", "belopp_ore": 500, "betalning": "kontant", "ts": "2026-03-11T09:15:00"},
]


def test_a3_worked_example_full_replay(srv):
    """Covers FR-9, FR-10, FR-11, FR-12, FR-13, FR-14(a), FR-5, FR-6, A-3 —
    replay §Data steps 1–22 in order on a factory-empty service: every 201
    body is the pinned kvitto row (ids 1..11 in recording order — the
    table's id column IS the step-to-id map); every refused step answers its
    pinned status + byte-exact NFC error and records NOTHING (each refused
    leg re-reads the ledger and finds the same row count)."""
    rows = replay(srv, through=22)
    assert rows == WORKED_ROWS_1_11, \
        "A-3: final ledger differs from the pinned 11 rows of §Data: {!r}".format(rows)


def test_a16_id_set_gap_free_and_unknown_ids_404(srv):
    """Covers FR-7, FR-8, FR-14, FR-15, A-16, E7 — after §Data steps 1–22
    (11 recorded + 11 refused POSTs) GET /api/kvitton holds exactly 11 rows,
    ids exactly {1..11} ascending with no gaps (the 11 refused POSTs consumed
    nothing, FR-14(a)); the receipt number IS id (FR-7), GET by each id
    returns exactly that row; id 12 and the never-normalized malformed
    segments (0, 007, -3, abc, 1.5) are 404 with FR-3 shape."""
    rows = replay(srv, through=22)
    ids = [row["id"] for row in rows]
    assert len(rows) == 11 and ids == list(range(1, 12)), \
        "FR-14(a)/E7: id set must be exactly {{1..11}} with no gaps, got {!r}".format(ids)

    for row in WORKED_ROWS_1_11:
        r = srv.kvitto(row["id"])
        assert r.status_code == 200 and r.json() == row, \
            "FR-15: GET /api/kvitton/{} must return exactly the row, got {} {!r}".format(
                row["id"], r.status_code, r.text[:120])

    # 12 was never recorded (refused POSTs consume no id) and the malformed
    # segments never normalize into a valid id (FR-15: matched literally).
    for segment in ("12", "0", "007", "-3", "abc", "1.5"):
        srv.expect_error(srv.kvitto(segment), 404)
