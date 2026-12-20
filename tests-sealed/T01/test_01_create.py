"""T01 create-endpoint acceptance tests (FR-1..FR-10) against the live server."""
from datetime import datetime, timedelta, timezone

from conftest import (
    ALT_URL,
    CODE_RE,
    DUP_URL,
    S_FTP,
    S_HTTP,
    VALID_URL,
    parse_rfc3339_utc,
    rfc3339_utc,
)


def test_fr1_server_answers_on_exported_port(base_url, seeded, tools):
    """Covers FR-1."""
    assert base_url.startswith("http://127.0.0.1:")
    r = tools.stats(seeded[0]["code"])
    assert r.status_code == 200, (
        "seeded active entry must read via stats on the harness port, got %d" % r.status_code
    )


def test_fr2_create_with_expires_in_seconds(tools):
    """Covers FR-2."""
    t0 = datetime.now(timezone.utc)
    body = tools.create(url=VALID_URL, expires_in_seconds=600)
    assert set(["code", "url", "expires_at"]) <= set(body), "201 body fields: %r" % (body,)
    assert body["url"] == VALID_URL, "url must echo the input exactly: %r" % (body["url"],)
    exp = parse_rfc3339_utc(body["expires_at"])
    delta = (exp - t0).total_seconds()
    assert 595 <= delta <= 607, "expires_at should be ~now+600s, delta was %.1f s" % delta
    r = tools.redirect(body["code"])
    assert r.status_code == 302, "entry must be active immediately, got %d" % r.status_code
    assert r.headers.get("Location") == VALID_URL


def test_fr3_create_with_future_expires_at(tools):
    """Covers FR-3."""
    instant = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(microsecond=0)
    supplied = rfc3339_utc(instant)
    body = tools.create(url=ALT_URL, expires_at=supplied)
    assert body["url"] == ALT_URL
    got = parse_rfc3339_utc(body["expires_at"])
    assert got == instant, "expires_at %r must equal supplied instant %r" % (
        body["expires_at"], supplied
    )


def test_fr3_expires_at_in_the_past_rejected(tools):
    """Covers FR-3."""
    past = rfc3339_utc(datetime.now(timezone.utc) - timedelta(hours=1))
    r = tools.post_url({"url": VALID_URL, "expires_at": past})
    assert r.status_code == 400, "an expiry in the past is a bad request, got %d" % r.status_code
    assert isinstance(r.json().get("error"), str)


def test_fr4_default_expiry_24h(tools):
    """Covers FR-4."""
    t0 = datetime.now(timezone.utc)
    body = tools.create(url=VALID_URL)
    t1 = datetime.now(timezone.utc)
    exp = parse_rfc3339_utc(body["expires_at"])
    assert (exp - t0).total_seconds() >= 86398.0, (
        "default expiry below creation+86400-2s: %r" % body["expires_at"]
    )
    assert (exp - t1).total_seconds() <= 86402.0, (
        "default expiry above creation+86400+2s: %r" % body["expires_at"]
    )


def test_fr5_both_expiry_fields_rejected(tools, seeded):
    """Covers FR-5."""
    total_before = tools.cli_total()
    future = rfc3339_utc(datetime.now(timezone.utc) + timedelta(hours=1))
    r = tools.post_url({"url": VALID_URL, "expires_in_seconds": 100, "expires_at": future})
    assert r.status_code == 400, "both expiry fields together is a bad request, got %d" % r.status_code
    err = r.json()
    assert isinstance(err.get("error"), str), "400 body must be a JSON error object: %r" % (err,)
    assert tools.cli_total() == total_before, "a rejected create must add no row"


def test_fr6_max_redirects_accepted_with_each_expiry_form(tools):
    """Covers FR-6."""
    future = rfc3339_utc(datetime.now(timezone.utc) + timedelta(hours=3))
    a = tools.create(url=VALID_URL, expires_in_seconds=3600, max_redirects=3)
    b = tools.create(url=ALT_URL, expires_at=future, max_redirects=2)
    c = tools.create(url=DUP_URL, max_redirects=5)
    for body, cap in ((a, 3), (b, 2), (c, 5)):
        s = tools.stats(body["code"])
        assert s.status_code == 200
        sj = s.json()
        assert sj["remaining_redirects"] == cap, (
            "fresh entry must expose full redirect budget %d, got %r" % (cap, sj)
        )
        assert sj["hits"] == 0


def test_fr7_code_shape_and_uniqueness(tools):
    """Covers FR-7."""
    codes = [tools.create(url=VALID_URL)["code"] for _ in range(12)]
    for code in codes:
        assert CODE_RE.fullmatch(code), "code %r violates 8-char alphanumeric contract" % (code,)
    assert len(set(codes)) == len(codes), "codes must be unique, got %r" % (codes,)


def test_fr8_duplicate_urls_get_distinct_independent_codes(tools):
    """Covers FR-8."""
    first = tools.create(url=DUP_URL, expires_in_seconds=3600)
    second = tools.create(url=DUP_URL, expires_in_seconds=3600)
    assert first["code"] != second["code"], "same URL twice must yield distinct codes"
    for entry in (first, second):
        r = tools.redirect(entry["code"])
        assert r.status_code == 302, "both duplicates must redirect independently, got %d" % r.status_code
        assert r.headers.get("Location") == DUP_URL
    for entry in (first, second):
        sj = tools.stats(entry["code"]).json()
        assert sj["hits"] == 1, "each duplicate counts its own click: %r" % (sj,)


def test_fr9_malformed_url_rejected(tools):
    """Covers FR-9."""
    bad_payloads = [
        {},                                       # url missing
        {"url": ""},                              # url empty
        {"url": "   "},                           # blank string
        {"url": 123},                             # not a string
        {"url": None},                            # not a string
        {"url": ["x"]},                           # not a string
        {"url": "example.com/path"},              # no scheme
        {"url": "/relative/path"},                # no scheme
        {"url": "example.com:80/x"},              # wrong scheme
        {"url": S_FTP + "://example.com"},         # non-http(s) scheme
        {"url": "mailto:someone@example.com"},     # non-http(s) scheme
        {"url": S_HTTP + "://"},                   # scheme only, no host
        {"url": S_HTTP + ":///only-a-path"},       # no host
    ]
    total_before = tools.cli_total()
    for payload in bad_payloads:
        r = tools.post_url(dict(payload, expires_in_seconds=60))
        assert r.status_code == 400, "malformed url %r must be 400, got %d" % (payload, r.status_code)
        err = r.json()
        assert isinstance(err.get("error"), str), "400 body must be a JSON error object: %r" % (err,)
    assert tools.cli_total() == total_before, "rejected creates must add no rows"


def test_fr10_bad_expires_in_seconds_rejected(tools):
    """Covers FR-10."""
    bad_values = [0, -1, -999999, "10", "abc", 2.5, [], {}, False]
    total_before = tools.cli_total()
    for value in bad_values:
        r = tools.post_url({"url": VALID_URL, "expires_in_seconds": value})
        assert r.status_code == 400, (
            "expires_in_seconds %r (non-positive or non-integer) must be 400, got %d"
            % (value, r.status_code)
        )
        err = r.json()
        assert isinstance(err.get("error"), str), "400 body must be a JSON error object: %r" % (err,)
    assert tools.cli_total() == total_before, "rejected creates must add no rows"
