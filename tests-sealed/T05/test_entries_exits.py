"""Entry/exit state machine, FR-13 datetime validation, capacity refusal
(byte-pinned), fee-tier boundaries, event ledger. Covers FR-13..FR-21,
EB-1..EB-6, and the Q2/Q4 rulings."""


def test_fr14_entry_ok_first_event_any_ts(srv, seeded):
    """Covers FR-14, FR-15 (first-event clause), FR-10 — a registered plate's
    entry returns 201 with exactly {"plate","garage_id","kind":"entry","ts"}
    and takes its garage from the registration (garage 1 here, not the
    request); a plate's FIRST recorded event accepts any FR-13-valid ts,
    even a far-past one, and garage_id follows the registration."""
    srv, g = seeded
    r = srv.entry("ABC123", "2026-03-02T08:15:00")
    assert r.status_code == 201
    srv.expect_json_ct(r)
    assert r.json() == {"plate": "ABC123", "garage_id": 1, "kind": "entry",
                        "ts": "2026-03-02T08:15:00"}, \
        "FR-14: entry body shape violated: {!r}".format(r.json())

    past = srv.entry("DEF456", "2000-01-01T00:00:00")  # first event: any valid ts
    assert past.status_code == 201 and past.json()["garage_id"] == 1, \
        "FR-15: a plate's very first event must accept any valid ts, got {}".format(past.status_code)


def test_fr15_entry_refusals(srv, seeded):
    """Covers FR-15, EB-2, Q2 — a second entry while a session is open is 409
    and records nothing (the state machine itself refuses repetition, so a
    retried request can never double-record); an entry for an unregistered
    plate is 404."""
    srv, g = seeded
    assert srv.entry("ABC123", "2026-03-01T10:00:00").status_code == 201
    retry = srv.entry("ABC123", "2026-03-01T11:00:00")  # open session → 409
    srv.expect_error(retry, 409)
    ev = srv.events("ABC123").json()
    assert len(ev) == 1, "EB-2/Q2: a refused entry records nothing, events now {!r}".format(ev)
    assert srv.garage_detail(1).json()["parked_count"] == 1

    srv.expect_error(srv.entry("NOSUCH99", "2026-03-01T12:00:00"), 404)  # unregistered


def test_fr15_entry_ts_must_be_strictly_later(srv, seeded):
    """Covers FR-15, EB-3 (state-vs-format split) — after events exist, an
    entry whose ts is EARLIER than or EQUAL to the plate's most recent
    recorded event is a 409 state refusal (not 400 — the ts is well-formed);
    strictly later succeeds."""
    srv, g = seeded
    assert srv.entry("ABC123", "2026-03-01T10:00:00").status_code == 201
    assert srv.exit_plate("ABC123", "2026-03-01T12:00:00").status_code == 201

    srv.expect_error(srv.entry("ABC123", "2026-03-01T11:30:00"), 409)   # earlier than last event
    srv.expect_error(srv.entry("ABC123", "2026-03-01T12:00:00"), 409)   # equal to last event
    assert len(srv.events("ABC123").json()) == 2, "refused entries must record nothing"

    ok = srv.entry("ABC123", "2026-03-01T12:00:01")                      # strictly later
    assert ok.status_code == 201


def test_fr13_malformed_datetimes_400(srv, seeded):
    """Covers FR-13, EB-3, Q1 — every listed malformed instant is a 400 from
    entry and exit alike: space separator, missing seconds, Z suffix, +02:00
    offset, fractional seconds, a non-leap 2026-02-29 and a real-impossible
    2026-02-30, garbage, and a missing ts key. Counter-legs: the leap day
    2028-02-29 (real per FR-13) is accepted, and a format-400 never mutates
    the ledger (the still-open session exits normally afterwards)."""
    srv, g = seeded
    bad_ts = [
        "2026-03-02 08:15",              # EB-3: space instead of T, missing seconds
        "2026-03-02T08:15",              # EB-3: seconds missing
        "2026-03-02T08:15:00Z",          # EB-3/Q1: timezone suffix
        "2026-03-02T08:15:00+02:00",     # Q1: UTC offset
        "2026-03-02T08:15:00.500",       # Q1: fractional seconds
        "2026-02-29T00:00:00",           # EB-3/FR-13: 2026 is not a leap year
        "2026-02-30T00:00:00",           # FR-13: not a real day of the month
        "not-a-date",
    ]
    for ts in bad_ts:
        srv.expect_error(srv.entry("ABC123", ts), 400)
    srv.expect_error(srv.post("/api/plates/ABC123/entry", json={}), 400)  # ts missing
    assert srv.events("ABC123").json() == [], "a format-400 entry must record nothing"

    assert srv.entry("ABC123", "2028-02-29T12:00:00").status_code == 201, \
        "FR-13: 2028-02-29 IS a real Gregorian moment and must be accepted"

    # Malformed exit ts: 400 at every leg, session untouched (still open).
    for ts in bad_ts:
        srv.expect_error(srv.exit_plate("ABC123", ts), 400)
    srv.expect_error(srv.post("/api/plates/ABC123/exit", json={}), 400)
    ok = srv.exit_plate("ABC123", "2028-02-29T12:00:30")
    assert ok.status_code == 201 and ok.json()["minutes"] == 0, \
        "format-400 exits must not mutate the open session"


def test_fr16_capacity_refusal_byte_pinned(srv, seeded):
    """Covers FR-16, EB-1, Q4, worked-example step 3 — with parked_count at
    capacity the (capacity+1)-th entry is 409 and NOTHING is recorded; the
    refusal body is byte-pinned: parsed single key "error" == "Garaget är
    fullt" AND the raw bytes carry ä as UTF-8 0xC3 0xA4 (not \\u escapes,
    not an entity); garage parked_count and the plate's events are
    unchanged; the retry answers with identical bytes."""
    srv, g = seeded
    assert srv.entry("ABC123", "2026-03-02T08:15:00").status_code == 201
    assert srv.entry("XYZ789", "2026-03-02T09:00:00").status_code == 201  # garage now full

    r = srv.entry("DEF456", "2026-03-02T09:10:00")
    err = srv.expect_error(r, 409)
    assert err == "Garaget är fullt", \
        "FR-16: refusal copy must be exactly 'Garaget är fullt', got {!r}".format(err)
    assert b"Garaget \xc3\xa4r fullt" in r.content, \
        "FR-16: ä must be encoded as UTF-8 bytes 0xC3 0xA4 on the wire, raw body {!r}".format(r.content)

    assert srv.garage_detail(1).json()["parked_count"] == 2, \
        "EB-1: parked_count must be unchanged by a refused entry"
    assert srv.events("DEF456").json() == [], "FR-16: a refused entry records nothing"

    r2 = srv.entry("DEF456", "2026-03-02T09:10:00")
    assert r2.status_code == 409 and r2.content == r.content, \
        "FR-27: the identical refusal must answer byte-identically"


def test_q4_earlier_ts_cannot_dodge_capacity(srv, seeded):
    """Covers Q4, FR-16 — a refused entry stays refused even if its ts is
    earlier than an already-recorded exit: capacity reads the RECORDED
    ledger state (open sessions), never the instants. Garage 2 (Väst,
    capacity 1) gets one recorded exit and one open session, then a fresh
    plate tries an entry timestamped BEFORE that recorded exit."""
    srv, g = seeded
    g2 = g["g2"]
    srv.register(g2, "Q4A1", "Anna")
    srv.register(g2, "Q4B2", "Bo")
    srv.register(g2, "Q4C3", "Eva")

    assert srv.entry("Q4A1", "2026-03-01T10:00:00").status_code == 201
    assert srv.exit_plate("Q4A1", "2026-03-01T11:00:00").status_code == 201   # a recorded exit
    assert srv.entry("Q4B2", "2026-03-01T12:00:00").status_code == 201         # garage full again

    r = srv.entry("Q4C3", "2026-03-01T08:00:00")   # earlier than the recorded exit at 11:00
    srv.expect_error(r, 409)
    assert r.json()["error"] == "Garaget är fullt", \
        "Q4: the timestamp-dodge refusal must be the capacity refusal, got {!r}".format(r.json())
    assert srv.events("Q4C3").json() == [], "Q4: nothing recorded"
    assert srv.garage_detail(g2).json()["parked_count"] == 1, "Q4: parked_count unchanged"


def test_fr18_fr20_exit_legs_and_sub_minute(srv, seeded):
    """Covers FR-18, FR-20, EB-5, EB-2 — exit returns 201 with exactly
    {"plate","garage_id","kind","ts","minutes","fee_sek"}; a stay shorter
    than a full minute floors to minutes 0 fee 0; an exit at the entry's
    EXACT second is 409 (instants must be strictly later — no zero/negative
    durations exist); an exit with no open session is 409; an exit for an
    unregistered plate is 404."""
    srv, g = seeded
    assert srv.entry("ABC123", "2026-03-01T10:00:00").status_code == 201

    srv.expect_error(srv.exit_plate("ABC123", "2026-03-01T10:00:00"), 409)  # EB-5: exact second
    srv.expect_error(srv.exit_plate("ABC123", "2026-03-01T09:59:00"), 409)  # FR-20: before entry

    r = srv.exit_plate("ABC123", "2026-03-01T10:00:30")   # EB-5: 30 s stay
    assert r.status_code == 201
    assert r.json() == {"plate": "ABC123", "garage_id": 1, "kind": "exit",
                        "ts": "2026-03-01T10:00:30", "minutes": 0, "fee_sek": 0}, \
        "FR-18/EB-5: sub-minute exit shape/arith violated: {!r}".format(r.json())

    srv.expect_error(srv.exit_plate("ABC123", "2026-03-01T11:00:00"), 409)  # EB-2: no open session
    srv.expect_error(srv.exit_plate("NOSUCH99", "2026-03-01T11:00:00"), 404)  # FR-20: unregistered


def test_fr19_fee_tier_boundaries(srv, seeded):
    """Covers FR-19, EB-6, Q5 — every pinned boundary BOTH sides on one
    plate's consecutive stays: 30→0, 31→15, 120→15, 121→30, 240→30, 241→60,
    480→60, 481→95; each exit body is asserted in full (minutes AND fee
    from the same floor division)."""
    srv, g = seeded
    srv.register(1, "BND01", "Bo")
    cycles = [
        # (entry, exit, expected minutes, expected fee_sek)
        ("2026-03-01T00:00:00", "2026-03-01T00:30:00", 30, 0),    # exactly 30 free
        ("2026-03-01T00:30:01", "2026-03-01T01:01:01", 31, 15),   # 31 → 15
        ("2026-03-01T01:01:02", "2026-03-01T03:01:02", 120, 15),  # exactly 120
        ("2026-03-01T03:01:03", "2026-03-01T05:02:03", 121, 30),  # 121 → 30
        ("2026-03-01T05:02:04", "2026-03-01T09:02:04", 240, 30),  # exactly 240
        ("2026-03-01T09:02:05", "2026-03-01T13:03:05", 241, 60),  # 241 → 60
        ("2026-03-01T13:03:06", "2026-03-01T21:03:06", 480, 60),  # exactly 480
        ("2026-03-01T21:03:07", "2026-03-02T05:04:07", 481, 95),  # 481 → 95
    ]
    for entry_ts, exit_ts, minutes, fee in cycles:
        assert srv.entry("BND01", entry_ts).status_code == 201, \
            "tier-cycle entry at {} refused".format(entry_ts)
        r = srv.exit_plate("BND01", exit_ts)
        assert r.status_code == 201, "tier-cycle exit at {} got {}".format(exit_ts, r.status_code)
        assert r.json() == {"plate": "BND01", "garage_id": 1, "kind": "exit",
                            "ts": exit_ts, "minutes": minutes, "fee_sek": fee}, \
            "FR-19: {}→{} must be {} min / {} SEK, got {!r}".format(entry_ts, exit_ts, minutes, fee, r.json())


def test_fr21_event_ledger_ids_and_kinds(srv, seeded):
    """Covers FR-21, Q9 — events come back [{"id","kind","ts"}] with
    SYSTEM-WIDE ids 1,2,3... in recording order (interleaving two plates
    proves the ids are global, not per-plate), kind exactly "entry"/"exit";
    a registered plate with no events answers []; an unregistered plate 404."""
    srv, g = seeded
    assert srv.entry("ABC123", "2026-03-01T10:00:00").status_code == 201   # id 1
    assert srv.entry("XYZ789", "2026-03-01T10:05:00").status_code == 201   # id 2
    assert srv.exit_plate("ABC123", "2026-03-01T11:00:00").status_code == 201  # id 3
    assert srv.exit_plate("XYZ789", "2026-03-01T11:30:00").status_code == 201  # id 4

    r = srv.events("ABC123")
    assert r.status_code == 200
    srv.expect_json_ct(r)
    assert r.json() == [
        {"id": 1, "kind": "entry", "ts": "2026-03-01T10:00:00"},
        {"id": 3, "kind": "exit", "ts": "2026-03-01T11:00:00"},
    ], "FR-21: system-wide event ids / per-plate order violated"
    assert srv.events("XYZ789").json() == [
        {"id": 2, "kind": "entry", "ts": "2026-03-01T10:05:00"},
        {"id": 4, "kind": "exit", "ts": "2026-03-01T11:30:00"},
    ], "FR-21: interleaved plate must carry the global ids 2 and 4"

    assert srv.events("DEF456").json() == [], "FR-21: registered with no events answers []"
    srv.expect_error(srv.events("NOSUCH99"), 404)
