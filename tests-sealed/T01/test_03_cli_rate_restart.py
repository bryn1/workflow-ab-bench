"""T01 rate limiting, admin CLI and restart persistence (FR-16..FR-18, FR-23..FR-25).

FR-16..FR-18 run against DEDICATED spawned servers (own process = own fresh
20-per-60s sliding window per spec.md), so the boundary is measured on a
budget no earlier suite traffic touched: exactly 20 served requests pass and
the 21st is 429 — both edges pinned, independent of anything the rest of the
suite sent to 127.0.0.1. FR-23/24/25 likewise use their own database files and
their own server processes (FR-25 on a restarted pair).
"""
import signal
import time
from datetime import datetime, timezone

import requests

from conftest import ALT_URL, DATE_RE, TIMEOUT, VALID_URL


def _create_at(base, url, **extra):
    r = requests.post(base + "/api/urls", json=dict(extra, url=url), timeout=TIMEOUT)
    assert r.status_code == 201, "create on temp server -> %d: %s" % (r.status_code, r.text[:300])
    return r.json()["code"]


def _redirect_at(base, code, headers=None):
    return requests.get(
        base + "/s/" + code, headers=headers, timeout=TIMEOUT, allow_redirects=False
    )


def _stats_at(base, code):
    return requests.get(base + "/api/urls/" + code + "/stats", timeout=TIMEOUT)


def _delete_at(base, code):
    return requests.delete(base + "/api/urls/" + code, timeout=TIMEOUT)


def _fresh_server(tmp_path, tools, name):
    """A dedicated server process: own db file, own port, fresh rate budget."""
    db = str(tmp_path / name)
    tools.cli_db_init(db)
    return tools.spawn(db)


def _error_json(body):
    assert isinstance(body.get("error"), str), "expected a JSON error object, got %r" % (body,)


def test_fr16_twenty_served_then_429_fresh_window(tools, tmp_path):
    """Covers FR-16 on a fresh 60-second window: both boundaries pinned."""
    srv = _fresh_server(tmp_path, tools, "t01-fr16.db")
    try:
        code = _create_at(srv.base_url, ALT_URL, expires_in_seconds=3600)
        for i in range(20):
            r = _redirect_at(srv.base_url, code)
            assert r.status_code == 302, (
                "on a fresh budget the first 20 served requests must all be 302; request %d "
                "got %d (fewer than 20 served violates the pinned 20-per-60s)" % (i + 1, r.status_code)
            )
        r = _redirect_at(srv.base_url, code)
        assert r.status_code == 429, (
            "the 21st served request inside the same 60-second window must be 429; got %d "
            "(a budget looser than the pinned 20 lets a wrong impl pass)" % r.status_code
        )
        _error_json(r.json())
    finally:
        srv.stop()


def test_fr17_x_forwarded_for_never_splits_or_bypasses_limit(tools, tmp_path):
    """Covers FR-17: on a fresh budget spoofed XFF values share ONE connection-address budget."""
    srv = _fresh_server(tmp_path, tools, "t01-fr17.db")
    try:
        code = _create_at(srv.base_url, ALT_URL, expires_in_seconds=3600)
        statuses = []
        first_429 = None
        err_body = None
        for i in range(22):
            headers = {"X-Forwarded-For": "203.0.113." + str(i % 250 + 1)}
            r = _redirect_at(srv.base_url, code, headers=headers)
            if r.status_code == 429:
                first_429 = len(statuses)
                err_body = r.json()
                break
            statuses.append(r.status_code)
        assert first_429 == 20, (
            "spoofing X-Forwarded-For per request must not split identity or bypass the limit: "
            "on a fresh budget the first 429 must come after exactly 20 served requests, "
            "served=%r, first_429=%r (None => spoofing bypassed the budget entirely; a smaller "
            "number => non-redirect traffic counted or the budget is too strict)"
            % (statuses, first_429)
        )
        assert all(s == 302 for s in statuses), "served-before-throttle responses must be 302: %r" % (statuses,)
        _error_json(err_body)
        for spoof in ("192.0.2.5", "198.51.100.77"):
            r = _redirect_at(srv.base_url, code, headers={"X-Forwarded-For": spoof})
            assert r.status_code == 429, (
                "a different X-Forwarded-For on the same connection shares the spent budget, got %d"
                % r.status_code
            )
    finally:
        srv.stop()


def test_fr18_creates_stats_deletes_buy_no_redirect_headroom(tools, tmp_path):
    """Covers FR-18 on a fresh budget: the non-redirect surface counts NOTHING toward 20."""
    srv = _fresh_server(tmp_path, tools, "t01-fr18.db")
    try:
        code = _create_at(srv.base_url, ALT_URL, expires_in_seconds=3600)
        for i in range(19):
            r = _redirect_at(srv.base_url, code)
            assert r.status_code == 302, "served request %d of 19 must be 302, got %d" % (i + 1, r.status_code)
        # Interleave the non-redirect surface right before the boundary: one create,
        # one stats read, one delete, one more create. Counted, any of them would
        # spend the budget before the 20th SERVED request.
        extra = _create_at(srv.base_url, VALID_URL, expires_in_seconds=3600)
        s = _stats_at(srv.base_url, extra)
        assert s.status_code == 200, "stats reads are never throttled, got %d" % s.status_code
        d = _delete_at(srv.base_url, extra)
        assert d.status_code == 204, "deletes are never throttled, got %d" % d.status_code
        _create_at(srv.base_url, VALID_URL, expires_in_seconds=3600)  # a 4th create, also non-counting
        r20 = _redirect_at(srv.base_url, code)
        assert r20.status_code == 302, (
            "the 20th SERVED request must still be a 302 after one create, one stats read, one "
            "delete and another create; got %d — create/stats/delete traffic bought negative "
            "headroom, i.e. it counted toward the redirect limit" % r20.status_code
        )
        r21 = _redirect_at(srv.base_url, code)
        assert r21.status_code == 429, (
            "the boundary must sit at exactly 20 served requests even with non-redirect traffic "
            "interleaved; the 21st served got %d" % r21.status_code
        )
        _error_json(r21.json())
    finally:
        srv.stop()


def test_fr23_stats_cli_json_shape(tmp_path, tools):
    """Covers FR-23: pinned shape, top-10 cap with boundary ties, UTC date VALUES, non-deleted expired."""
    db = str(tmp_path / "t01-cli-shape.db")
    tools.cli_db_init(db)
    srv = tools.spawn(db)
    try:
        # 12 non-deleted entries A..L (E expires in 1s) plus M which expires and is
        # DELETED before the CLI runs. 12 entries make the pinned ten-highest cap
        # bite: the 0-hits tie group straddles the cut line, so hit-order, tie
        # order (code ascending) and the truncation are all exercised at once.
        hits = {"A": 4, "B": 3, "C": 2, "D": 1, "F": 1, "G": 1,
                "E": 0, "H": 0, "I": 0, "J": 0, "K": 0, "L": 0}
        day_start = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        codes = {}
        for label in sorted(hits):
            secs = 1 if label == "E" else 3600
            codes[label] = _create_at(srv.base_url, VALID_URL, expires_in_seconds=secs)
        codes["M"] = _create_at(srv.base_url, VALID_URL, expires_in_seconds=1)
        day_end = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        for label in ("A", "B", "C", "D", "F", "G"):
            for _ in range(hits[label]):
                r = _redirect_at(srv.base_url, codes[label])
                assert r.status_code == 302, "temp redirect %s expected 302, got %d" % (label, r.status_code)
        time.sleep(2)  # E and M cross their expiry
        dm = _delete_at(srv.base_url, codes["M"])
        assert dm.status_code == 204, "deleting an expired entry is 204 (FR-21), got %d" % dm.status_code
        obj = tools.cli_stats(db)
    finally:
        srv.stop()
    assert set(obj) == set(["created_per_day", "top_codes", "expired_count"]), (
        "CLI must print exactly the three pinned fields, got %r" % (sorted(obj),)
    )
    expected = sorted(
        ({"code": codes[k], "hits": v} for k, v in hits.items()),
        key=lambda row: (-row["hits"], row["code"]),
    )[:10]
    assert obj["top_codes"] == expected, (
        "top_codes must hold the ten highest-hit of the twelve non-deleted entries sorted by "
        "hits descending then code ascending across the cap boundary (deleted M excluded): %r"
        % (obj["top_codes"],)
    )
    assert len(obj["top_codes"]) == 10, (
        "twelve entries exist — the pinned top-10 truncation must bite, got %d rows"
        % len(obj["top_codes"])
    )
    rows = obj["created_per_day"]
    assert isinstance(rows, list) and rows, "one row per UTC day with creations: %r" % (rows,)
    allowed_days = {day_start, day_end}
    for row in rows:
        assert set(row) == set(["date", "count"]), "created_per_day row keys: %r" % (row,)
        assert DATE_RE.match(row["date"]), "date must be YYYY-MM-DD: %r" % (row,)
        assert row["date"] in allowed_days, (
            "date %r must equal the UTC calendar day the creations fell on (allowed: %r); "
            "a local-time bucketing impl lands here" % (row["date"], sorted(allowed_days))
        )
        assert isinstance(row["count"], int) and not isinstance(row["count"], bool), (
            "count must be an integer: %r" % (row,)
        )
        assert row["count"] > 0
    dates = [row["date"] for row in rows]
    assert len(dates) == len(set(dates)), (
        "created_per_day must carry one row per calendar day, got repeated day rows: %r" % (rows,)
    )
    if day_start == day_end:
        assert len(rows) == 1, "all creations share one UTC day; exactly one row expected: %r" % (rows,)
    total = sum(row["count"] for row in rows)
    # Whether deleting M retracts its creation-day count is not pinned by the
    # spec, so the honest bound is 12 or 13 — anything else miscounted.
    assert total in (12, 13), "created_per_day must count the 12/13 creations on this db, got %r" % (rows,)
    assert obj["expired_count"] == 1, (
        "expired_count counts non-deleted entries past their expires_at: only E (M expired but "
        "was deleted); a soft-delete-counting impl reports 2 here: %r" % (obj,)
    )


def test_fr24_stats_cli_on_fresh_empty_db(tmp_path, tools):
    """Covers FR-24."""
    db = str(tmp_path / "t01-cli-empty.db")
    tools.cli_db_init(db)
    obj = tools.cli_stats(db)
    assert set(obj) == set(["created_per_day", "top_codes", "expired_count"])
    assert obj["created_per_day"] == []
    assert obj["top_codes"] == []
    assert obj["expired_count"] == 0


def test_fr25_state_survives_restart(tmp_path, tools):
    """Covers FR-25."""
    db = str(tmp_path / "t01-restart.db")
    tools.cli_db_init(db)
    srv = tools.spawn(db)
    code = _create_at(srv.base_url, VALID_URL, expires_in_seconds=3600)
    r = _redirect_at(srv.base_url, code)
    assert r.status_code == 302, "pre-restart redirect must be 302, got %d" % r.status_code
    before = _stats_at(srv.base_url, code).json()
    assert before["hits"] == 1, "the one click must be counted pre-restart: %r" % (before,)
    # Ctrl-C the running server, then start it a second time on the same database.
    srv.stop(sig=signal.SIGINT)
    again = tools.spawn(db)
    try:
        resp = _stats_at(again.base_url, code)
        assert resp.status_code == 200, (
            "entry must exist after a restart against the same db, stats gave %d" % resp.status_code
        )
        after = resp.json()
        assert after["hits"] == before["hits"], (
            "accumulated hits must read back unchanged after restart: %r -> %r" % (before, after)
        )
        assert after["created_at"] == before["created_at"], (
            "created_at must be unchanged across restart: %r -> %r"
            % (before["created_at"], after["created_at"])
        )
        assert after["remaining_redirects"] == before["remaining_redirects"]
        rr = _redirect_at(again.base_url, code)
        assert rr.status_code == 302, "the stored entry must redirect after restart, got %d" % rr.status_code
        assert rr.headers.get("Location") == VALID_URL
    finally:
        again.stop()
