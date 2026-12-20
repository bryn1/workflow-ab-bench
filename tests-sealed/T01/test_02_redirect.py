"""T01 redirect/stats/delete acceptance tests (FR-11..FR-22).

Every GET on /s/<code> that answers 200/302/404/410 consumes one unit of the
shared 20-per-60s rate budget of this connection address (FR-16); together
with test_01_create.py this file stays under that budget, and no test here may
push the shared identity's served count toward 20. The rate-limit boundary
tests in test_03_cli_rate_restart.py measure the pinned 20/60s edge on their
own dedicated servers with fresh budgets. Serial file order is pinned at
collection in conftest.
"""
import time
from datetime import datetime, timedelta, timezone

from conftest import (
    UNKNOWN_CODE,
    VALID_URL,
    ALT_URL,
    parse_rfc3339_utc,
    rfc3339_utc,
)


def _error_json(resp):
    body = resp.json()  # a non-JSON error body is an honest failure
    assert isinstance(body.get("error"), str), "expected JSON error object, got %r" % (body,)


def test_fr11_redirect_302_with_exact_location(tools):
    """Covers FR-11."""
    entry = tools.create(url=VALID_URL, expires_in_seconds=3600)
    r = tools.redirect(entry["code"])
    assert r.status_code == 302, "live entry must answer 302, got %d" % r.status_code
    assert r.headers.get("Location") == VALID_URL, (
        "Location must equal the stored URL exactly, got %r" % (r.headers.get("Location"),)
    )


def test_fr12_unknown_code_404(tools):
    """Covers FR-12."""
    r = tools.redirect(UNKNOWN_CODE)
    assert r.status_code == 404, "unknown code must answer 404, got %d" % r.status_code
    _error_json(r)


def test_fr13_expired_code_410(tools):
    """Covers FR-13, including the pinned at-or-after boundary (spec §Edge cases)."""
    entry = tools.create(url=VALID_URL, expires_in_seconds=1)
    time.sleep(2)
    r = tools.redirect(entry["code"])
    assert r.status_code == 410, (
        "entry at/after its expires_at must answer 410, got %d" % r.status_code
    )
    _error_json(r)
    # Exact-instant leg: FR-13 pins "at or after" (edge case: exactly at
    # expires_at -> 410). Create an entry whose expires_at is a whole-second
    # instant, then bias the request to the first instant the clock reaches it.
    # A compliant server receives the request at-or-after its own stored
    # instant and must answer 410; a strict-after (`now > expires_at`) impl
    # with a second-granularity clock serves 302 here and goes red.
    instant = (datetime.now(timezone.utc) + timedelta(seconds=3)).replace(microsecond=0)
    boundary = tools.create(url=ALT_URL, expires_at=rfc3339_utc(instant))
    now = datetime.now(timezone.utc)
    while now < instant:
        time.sleep(0.005)
        now = datetime.now(timezone.utc)
    rb = tools.redirect(boundary["code"])
    assert rb.status_code == 410, (
        "a request received at or after expires_at is expired (FR-13 pins at-or-after, "
        "not strictly after); got %d at the biased boundary instant" % rb.status_code
    )
    _error_json(rb)


def test_fr14_max_redirects_budget_exhaustion(tools):
    """Covers FR-14."""
    entry = tools.create(url=VALID_URL, expires_in_seconds=3600, max_redirects=2)
    for i in range(2):
        r = tools.redirect(entry["code"])
        assert r.status_code == 302, "redirect %d of budget 2 must be 302, got %d" % (i + 1, r.status_code)
    for i in range(2):
        r = tools.redirect(entry["code"])
        assert r.status_code == 410, (
            "request after the budget is spent must be 410, got %d" % r.status_code
        )
        _error_json(r)
    sj = tools.stats(entry["code"]).json()
    assert sj["hits"] == 2 and sj["remaining_redirects"] == 0, (
        "stats must show the exhausted budget: %r" % (sj,)
    )


def test_fr15_only_served_302s_count_and_consume_budget(tools):
    """Covers FR-15."""
    entry = tools.create(url=VALID_URL, expires_in_seconds=3600, max_redirects=1)
    miss = tools.redirect(UNKNOWN_CODE)
    assert miss.status_code == 404
    hit = tools.redirect(entry["code"])
    assert hit.status_code == 302, (
        "a failed lookup must not consume the redirect budget, got %d" % hit.status_code
    )
    sj = tools.stats(entry["code"]).json()
    assert sj["hits"] == 1, "only served 302s increment hits: %r" % (sj,)
    assert sj["remaining_redirects"] == 0
    later = tools.redirect(entry["code"])
    assert later.status_code == 410, "budget consumed by the single 302: %d" % later.status_code


def test_fr19_stats_fields_and_types(tools):
    """Covers FR-19."""
    plain = tools.create(url=VALID_URL, expires_in_seconds=3600)
    s = tools.stats(plain["code"])
    assert s.status_code == 200
    sj = s.json()
    assert set(["created_at", "hits", "remaining_redirects"]) <= set(sj), "stats fields: %r" % (sj,)
    created = parse_rfc3339_utc(sj["created_at"])
    assert abs(created.timestamp()) > 0  # parsed without error and is a real instant
    assert isinstance(sj["hits"], int) and not isinstance(sj["hits"], bool), (
        "hits must be an integer: %r" % (sj,)
    )
    assert sj["hits"] >= 0
    assert sj["remaining_redirects"] is None, (
        "no max_redirects means remaining_redirects is null: %r" % (sj,)
    )
    capped = tools.create(url=ALT_URL, expires_in_seconds=3600, max_redirects=4)
    cj = tools.stats(capped["code"]).json()
    assert isinstance(cj["remaining_redirects"], int) and not isinstance(cj["remaining_redirects"], bool)
    assert cj["remaining_redirects"] == 4


def test_fr20_stats_alive_for_expired_and_exhausted_gone_for_deleted_unknown(tools, seeded):
    """Covers FR-20."""
    expired = tools.stats(seeded[1]["code"])
    assert expired.status_code == 200, (
        "stats must answer 200 for an expired entry, got %d" % expired.status_code
    )
    capped = seeded[2]["code"]
    for i in range(2):
        r = tools.redirect(capped)
        assert r.status_code == 302, "seeded capped entry %d: expected 302, got %d" % (i + 1, r.status_code)
    drained = tools.redirect(capped)
    assert drained.status_code == 410, "seeded capped entry must drain to 410, got %d" % drained.status_code
    sj = tools.stats(capped).json()
    assert sj["hits"] == 2 and sj["remaining_redirects"] == 0, "exhausted stats: %r" % (sj,)
    unknown = tools.stats(UNKNOWN_CODE)
    assert unknown.status_code == 404
    _error_json(unknown)
    doomed = tools.create(url=VALID_URL, expires_in_seconds=3600)
    assert tools.delete(doomed["code"]).status_code == 204
    gone = tools.stats(doomed["code"])
    assert gone.status_code == 404, "stats of a deleted code must be 404, got %d" % gone.status_code
    _error_json(gone)


def test_fr21_delete_is_permanent_across_endpoints(tools):
    """Covers FR-21."""
    entry = tools.create(url=VALID_URL, expires_in_seconds=3600)
    d = tools.delete(entry["code"])
    assert d.status_code == 204, "delete of a live entry must be 204, got %d" % d.status_code
    assert d.content == b"", "204 must carry no body, got %r" % (d.content[:80],)
    r = tools.redirect(entry["code"])
    assert r.status_code == 404, "redirect after delete must be 404, got %d" % r.status_code
    _error_json(r)
    s = tools.stats(entry["code"])
    assert s.status_code == 404, "stats after delete must be 404, got %d" % s.status_code
    _error_json(s)
    again = tools.delete(entry["code"])
    assert again.status_code == 404, "a repeated delete is a not-found, got %d" % again.status_code
    _error_json(again)
    expiring = tools.create(url=VALID_URL, expires_in_seconds=1)
    time.sleep(2)
    de = tools.delete(expiring["code"])
    assert de.status_code == 204, (
        "deleting an expired entry is still 204 and removes it, got %d" % de.status_code
    )


def test_fr22_delete_unknown_code_404(tools):
    """Covers FR-22."""
    r = tools.delete(UNKNOWN_CODE)
    assert r.status_code == 404, "delete of a never-existing code must be 404, got %d" % r.status_code
    _error_json(r)
    assert tools.stats(UNKNOWN_CODE).status_code == 404
