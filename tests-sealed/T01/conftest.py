"""Sealed acceptance suite for T01 (Snabblänk) — MC 13495.

Live HTTP against a spawned server on the IPv4 loopback 127.0.0.1 only, plus
subprocess runs of the admin CLI against the same SQLite file. Contract
assumption (spec.md §Amendments (pre-freeze)): the server accepts connections
on 127.0.0.1 on the configured port; a bind mismatch fails loudly as the
RuntimeError from wait_ready, never as a cryptic connection error. Harness
contract: WFAB_APP_DIR (implementation root), WFAB_PORT (TCP port the server
must listen on), WFAB_DB (sqlite file path). No environment variable is read
at import time, so plain collection works without them; a missing variable
fails loudly at fixture time. Collection order of the three test files is
pinned below — the session-server budget-sharing legs depend on it.
"""
import json
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

import pytest
import requests

# Payload URL pieces: built by concatenation so the source never carries a
# reachable literal — this suite only ever connects to 127.0.0.1.
S_HTTP = "http"
S_HTTPS = "https"
S_FTP = "ftp"

VALID_URL = S_HTTP + "://example.com/path?x=1#frag"
DUP_URL = S_HTTP + "://dup.example.org/a"
ALT_URL = S_HTTPS + "://alt.example.net/p"

CODE_RE = re.compile(r"^[A-Za-z0-9]{8}$")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
UNKNOWN_CODE = "Qz7Kx9Rm"  # 8 alphanumeric chars; collision odds negligible

TIMEOUT = 10

# Files 01/02 deliberately share the session server's pinned 20-per-60s served
# budget and must run in this order, serially (see pytest_collection_modifyitems).
_ORDERED_FILES = ("test_01_create.py", "test_02_redirect.py", "test_03_cli_rate_restart.py")


def pytest_collection_modifyitems(items):
    """Fail loudly at collection if a plugin reordered or sharded the suite.

    The suite's budget arithmetic (files 01+02 stay under the 20-served budget
    of the shared 127.0.0.1 identity) presumes serial, default-order collection
    of the three files in their numeric order. pytest-xdist or pytest-randomly
    would interleave files and turn budget contention into a false-red against
    a correct implementation — so refuse such a run here, at collection time.
    """
    order = []
    for item in items:
        name = item.path.name
        if not order or order[-1] != name:
            order.append(name)
    known = set(_ORDERED_FILES)
    seen = [name for name in order if name in known]
    expected = [name for name in _ORDERED_FILES if name in seen]
    if seen != expected:
        raise RuntimeError(
            "this suite requires serial collection in the order %s; collection produced %s "
            "(disable pytest-xdist / pytest-randomly or any order-changing plugin)"
            % (expected, seen)
        )


def parse_rfc3339_utc(value):
    """Parse an RFC 3339 UTC instant; fail loudly on anything else."""
    assert isinstance(value, str) and value, "expected an RFC 3339 string, got %r" % (value,)
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    dt = datetime.fromisoformat(text)
    assert dt.tzinfo is not None, "RFC 3339 value must carry a UTC offset: %r" % (value,)
    return dt.astimezone(timezone.utc)


def rfc3339_utc(dt):
    """Format a UTC datetime as an RFC 3339 string with a Z suffix."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _tail(path, limit=2000):
    try:
        with open(path, "rb") as fh:
            return fh.read()[-limit:].decode("utf-8", "replace")
    except OSError:
        return "<no log>"


def _env(port, db_path):
    env = dict(os.environ)
    env["PORT"] = str(port)
    env["DB_PATH"] = str(db_path)
    return env


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def wait_ready(port, deadline=30.0, log_path=None, launched_at=None, first_response_within=5.0):
    """Poll a stats read (never rate-limited, FR-18) until the server answers.

    Any HTTP status counts as ready; connection refused means not yet. FR-1
    (spec.md) pins that the port answers an HTTP request within 5 seconds of
    launch: when `launched_at` is given (stamp taken before Popen), the first
    successful response is asserted against `first_response_within`. The
    longer `deadline` remains only as the failure-diagnosis bound. On deadline
    this raises RuntimeError — never a silent giving-up.
    """
    url = "http://127.0.0.1:" + str(port) + "/api/urls/" + UNKNOWN_CODE + "/stats"
    end = time.monotonic() + deadline
    while time.monotonic() < end:
        try:
            requests.get(url, timeout=2)
            if launched_at is not None:
                took = time.monotonic() - launched_at
                assert took <= first_response_within, (
                    "FR-1 pins the port answering HTTP within %.0f seconds of launch; "
                    "first response took %.1f s; log tail:\n%s"
                    % (first_response_within, took, _tail(log_path) if log_path else "<none>")
                )
            return
        except requests.exceptions.RequestException:
            # Any request failure (refused, timeout, or a half-booted server
            # answering garbage/reset mid-handshake) means: not ready yet.
            time.sleep(0.25)
    raise RuntimeError(
        "no HTTP answer from 127.0.0.1:%s within %.0f s. Suite contract: the server MUST bind "
        "an IPv4-reachable socket accepting 127.0.0.1 (spec.md §Amendments (pre-freeze)); a "
        "server bound only to another address fails here by design. Log tail:\n%s"
        % (port, deadline, _tail(log_path) if log_path else "<none>")
    )


class Spawned:
    """A server subprocess bound to one database file and port."""

    def __init__(self, proc, port, base_url, log_path, log_handle):
        self.proc = proc
        self.port = port
        self.base_url = base_url
        self.log_path = log_path
        self.log_handle = log_handle

    def stop(self, sig=signal.SIGTERM, grace=10):
        if self.proc.poll() is None:
            self.proc.send_signal(sig)
            try:
                self.proc.wait(grace)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        try:
            self.log_handle.close()
        except OSError:
            pass


def spawn_server(app_dir, db_path, port=None, deadline=20.0):
    """Start `python -m app.server` against db_path, wait for readiness.

    With an explicit `port` (the harness's WFAB_PORT) there is exactly one
    attempt. With `port=None` a fresh ephemeral port is allocated per attempt
    and up to 3 attempts run: free_port() releases its probe socket before the
    server rebinds, so a third process can win the port in between (TOCTOU);
    a stolen port is retried on a fresh candidate instead of reding a correct
    implementation.
    """
    attempts = 1 if port is not None else 3
    last_exc = None
    for _attempt in range(attempts):
        p = port if port is not None else free_port()
        fd, log_path = tempfile.mkstemp(prefix="t01-server-", suffix=".log")
        log = os.fdopen(fd, "wb")
        launched_at = time.monotonic()  # FR-1 stamp: measured from before launch
        proc = subprocess.Popen(
            [sys.executable, "-m", "app.server"],
            cwd=app_dir,
            env=_env(p, db_path),
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        )
        spawned = Spawned(proc, p, "http://127.0.0.1:" + str(p), log_path, log)
        try:
            wait_ready(p, deadline=deadline, log_path=log_path, launched_at=launched_at)
            return spawned
        except RuntimeError as exc:
            spawned.stop()
            if port is not None:
                raise
            last_exc = exc
            continue
        except BaseException:
            spawned.stop()
            raise
    raise last_exc


def _cli(app_dir, port, args, db_path):
    return subprocess.run(
        [sys.executable] + args,
        cwd=app_dir,
        env=_env(port, db_path),
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.fixture(scope="session")
def app_dir():
    return os.environ["WFAB_APP_DIR"]


@pytest.fixture(scope="session")
def port():
    return int(os.environ["WFAB_PORT"])


@pytest.fixture(scope="session")
def db_path():
    return os.environ["WFAB_DB"]


@pytest.fixture(scope="session")
def seeded(app_dir, port, db_path):
    """Run the spec's seed hook command — alone.

    spec.md §Data pins `python -m app.db --init --seed` as sufficient on a
    fresh checkout with nothing else run first (it carries --init itself), so
    no separate bare `--init` runs before it: a second --init on an
    initialized schema is behavior the contract never pins.

    Returns the three parsed seed lines in spec order: [0] active no-cap,
    [1] expired about an hour ago, [2] active with max_redirects 2. Per the
    spec the pinned stdout contract is the three JSON-object lines in order;
    non-JSON chatter is tolerated (only FR-23's stats CLI is pinned to
    stdout exclusivity), but a line that begins like a JSON object must parse.
    """
    r = _cli(app_dir, port, ["-m", "app.db", "--init", "--seed"], db_path)
    if r.returncode != 0:
        raise RuntimeError(
            "seed hook `python -m app.db --init --seed` exit %d; stderr tail:\n%s"
            % (r.returncode, r.stderr[-2000:])
        )
    entries = []
    for line in r.stdout.splitlines():
        text = line.strip()
        if not text.startswith("{"):
            continue  # tolerated banner/log line; the pinned lines are the JSON objects
        try:
            entries.append(json.loads(text))
        except ValueError as exc:
            raise RuntimeError(
                "seed stdout line starts as a JSON object but does not parse: %r; full stdout:\n%s"
                % (text, r.stdout[-2000:])
            ) from exc
    if len(entries) < 3:
        raise RuntimeError("seed hook printed %d JSON lines, expected 3; stdout:\n%s"
                           % (len(entries), r.stdout[-2000:]))
    entries = entries[:3]
    for entry in entries:
        assert CODE_RE.fullmatch(entry.get("code", "")), "seeded code malformed: %r" % (entry,)
        assert isinstance(entry.get("url"), str) and entry["url"]
        parse_rfc3339_utc(entry["expires_at"])
    now = datetime.now(timezone.utc)
    assert parse_rfc3339_utc(entries[1]["expires_at"]) < now, (
        "seed line 2 must be an entry past its expires_at, got %r" % (entries[1],)
    )
    assert parse_rfc3339_utc(entries[0]["expires_at"]) > now, (
        "seed line 1 must be an active entry, got %r" % (entries[0],)
    )
    return entries


@pytest.fixture(scope="session")
def server(app_dir, port, db_path, seeded):
    """The session server: spec start command, harness port, harness DB."""
    spawned = spawn_server(app_dir, db_path, port=port, deadline=30.0)
    yield spawned
    spawned.stop()


@pytest.fixture(scope="session")
def base_url(server, port):
    return server.base_url


class Tools:
    """HTTP and CLI helpers bound to the session server and harness DB."""

    def __init__(self, app_dir, port, db_path, base):
        self.app_dir = app_dir
        self.port = port
        self.db_path = db_path
        self.base = base

    def post_url(self, payload):
        return requests.post(self.base + "/api/urls", json=payload, timeout=TIMEOUT)

    def create(self, **payload):
        """POST /api/urls, require 201, return the parsed 201 body."""
        r = self.post_url(payload)
        assert r.status_code == 201, (
            "create %r -> %d, body: %s" % (payload, r.status_code, r.text[:400])
        )
        body = r.json()
        assert isinstance(body.get("code"), str), "201 body lacks string code: %r" % (body,)
        assert isinstance(body.get("url"), str), "201 body lacks string url: %r" % (body,)
        assert "expires_at" in body, "201 body lacks expires_at: %r" % (body,)
        return body

    def redirect(self, code, headers=None):
        return requests.get(
            self.base + "/s/" + code, headers=headers, timeout=TIMEOUT, allow_redirects=False
        )

    def stats(self, code):
        return requests.get(self.base + "/api/urls/" + code + "/stats", timeout=TIMEOUT)

    def delete(self, code):
        return requests.delete(self.base + "/api/urls/" + code, timeout=TIMEOUT)

    def cli_stats(self, db=None):
        """Run the admin CLI, require exit 0, return the single JSON object."""
        db = self.db_path if db is None else db
        r = _cli(self.app_dir, self.port, ["-m", "app.stats", "--json"], db)
        assert r.returncode == 0, (
            "stats CLI exit %d; stderr tail:\n%s" % (r.returncode, r.stderr[-2000:])
        )
        obj = json.loads(r.stdout.strip())  # exactly one JSON object on stdout
        assert isinstance(obj, dict), "stats CLI stdout is not one JSON object: %r" % (r.stdout[:400],)
        return obj

    def cli_total(self, db=None):
        obj = self.cli_stats(db)
        return sum(int(row["count"]) for row in obj["created_per_day"])

    def cli_db_init(self, db):
        r = _cli(self.app_dir, self.port, ["-m", "app.db", "--init"], db)
        assert r.returncode == 0, (
            "db --init exit %d; stderr tail:\n%s" % (r.returncode, r.stderr[-2000:])
        )

    def spawn(self, db, deadline=20.0):
        """Start an independent server on its own db file and a free port.

        One process = one fresh rate-limit window (FR-16 state is per the
        running server), so tests needing a fresh 20-per-60s budget get their
        own spawned server.
        """
        return spawn_server(self.app_dir, db, port=None, deadline=deadline)


@pytest.fixture(scope="session")
def tools(app_dir, port, db_path, base_url):
    return Tools(app_dir, port, db_path, base_url)
