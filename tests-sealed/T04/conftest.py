"""Sealed acceptance suite — harness scaffolding for benchmark task T04.

T04 = recurring monthly fee schedule + delinquency follow-up
("Uppfoljning avgifter") on the BRF Syrsan admin app.

Harness contract (binding, per the authoring brief; the launch command, port
env and door posture below were PINNED at the pre-freeze fix pass from the
read-only reference clone at HEAD 9a9402f — see repo/tasks/T04/spec.md
"## Amendments (pre-freeze)", rows A-1..A-9 / MC 13495):

* The suite is configured by EXACTLY three host-provided env vars — no others
  are read from the harness:
      WFAB_APP_DIR  directory the server is launched from (the repo root, cwd)
      WFAB_PORT     TCP port the server binds (loopback only)
      WFAB_DB       scratch SQLite file for this run (BOSTADSRATT_DB)
* A single server process is spawned once per session with the boot command
  pinned by spec §Data amendment A-5. NOTE (docstring honesty fix, screen
  false-red row "launch contract"): the spec body's "Data and seed hooks"
  section pins only BOSTADSRATT_DB and the /api/seed/reset hook — the entry
  file and port env name are CLONE pins (A-5), not spec-body literals:
      cwd  = WFAB_APP_DIR (the repo root)
      argv = python app/server.py
      env  PORT = WFAB_PORT, BOSTADSRATT_DB = WFAB_DB,
           SYRSAN_DOOR_TOKEN = DOOR_TOKEN (below)
  Arming the door is also what skips the demo write-guard: app/main.py
  installs DemoWriteGuard (a 10-writes/300 s token bucket on EVERY mutating
  request, keyed by client IP — one shared 127.0.0.1 bucket here) only while
  the door token is unset, and this suite performs far more than 10 mutations
  (a POST /api/seed/reset before every test). This mirrors the app's own
  tests/conftest.py "collection posture". Every request therefore carries the
  door cookie syrsan_door = DOOR_TOKEN (app/door.py contract).
  (seed hooks run on boot; the expected-fee table starts empty on a fresh seed).
* Readiness is polled against the live HTTP server for at most 30s; failure is
  a loud RuntimeError (NEVER a skip).
* Per-test isolation uses the spec's own hook, POST /api/seed/reset (E8/FR-11),
  which restores the canonical 36-unit seed and wipes the expected-fee records
  (in this non-PUBLISH_MODE posture it answers 200; r_import.py seed_reset).
* The restart-persistence leg (FR-11 / acceptance #9) spawns an EXTRA server
  on a free loopback port against the SAME WFAB_DB file via the `spawn_server`
  fixture; every extra process is terminated at teardown.
* Only http://127.0.0.1:<port> is ever contacted; requests + pytest only.

Everything a test EXPECTS is derived from the spec/clarifications only; inputs
such as a unit's areal are read back from the live server, never hardcoded.
"""
import os
import socket
import subprocess
import sys
import tempfile
import time

import pytest
import requests

# Pinned door posture (amendment A-5; app/door.py + app/demo_guard.py at clone
# HEAD 9a9402f): door ARMED -> DemoWriteGuard skipped; every client session
# presents this cookie so the DoorGate lets the SPA and /api through.
DOOR_TOKEN = "wfab-sealed-suite-door-token"  # ASCII-only: latin-1 header encoding (bug found in green leg 2026-12-17)
DOOR_COOKIE = "syrsan_door"


# --- host contract: read ONLY the three WFAB_* variables ---------------------

def _require_app_dir() -> str:
    app_dir = os.environ.get("WFAB_APP_DIR")
    if not app_dir:
        raise RuntimeError(
            "WFAB_APP_DIR is not set; this sealed suite must be run by the "
            "benchmark harness which spawns the app server (see module docstring)."
        )
    if not os.path.isdir(app_dir):
        raise RuntimeError(f"WFAB_APP_DIR is not a directory: {app_dir!r}")
    return app_dir


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _resolve_port() -> int:
    raw = os.environ.get("WFAB_PORT")
    if raw:
        return int(raw)
    # Harness did not fix a port: pick a free loopback port for this run.
    return _free_port()


def _resolve_db() -> str:
    raw = os.environ.get("WFAB_DB")
    if raw:
        return raw
    fd, path = tempfile.mkstemp(prefix="wfab_t04_", suffix=".db")
    os.close(fd)
    return path


# --- server process helpers (shared by the session server and the            ---
# --- restart-persistence leg) --------------------------------------------------

def _spawn_server(app_dir: str, port: int, db_path: str):
    """Popen the amendment-A-5 boot: `python app/server.py` from the repo root
    with PORT + BOSTADSRATT_DB + the armed door token. Returns (proc, log)."""
    env = dict(os.environ)
    env["PORT"] = str(port)
    env["BOSTADSRATT_DB"] = db_path
    env["SYRSAN_DOOR_TOKEN"] = DOOR_TOKEN
    # Follow-up mutations run in the app's normal (non-PUBLISH) posture so the
    # seed/reset hook answers 200 (E8: reset's 403-under-PUBLISH_MODE is a
    # separate, unchanged posture not under test here).
    env.pop("PUBLISH_MODE", None)
    env.pop("BOSTADSRATT_PUBLISH_MODE", None)

    log = tempfile.NamedTemporaryFile(
        mode="w+b", prefix="wfab_t04_server_", suffix=".log", delete=False
    )
    proc = subprocess.Popen(
        [sys.executable, "app/server.py"],
        cwd=app_dir,
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    return proc, log


def _log_tail(log) -> str:
    log.flush()
    with open(log.name, "rb") as fh:
        return fh.read().decode("utf-8", "replace")[-4000:]


def _terminate(proc) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def _wait_ready(base_url: str, proc, log, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    last_err = None
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(
                "app/server.py exited during readiness (rc=%s):\n%s"
                % (proc.returncode, _log_tail(log))
            )
        try:
            r = requests.get(base_url + "/",
                             cookies={DOOR_COOKIE: DOOR_TOKEN}, timeout=2)
            if r.status_code < 500:
                return
        except Exception as exc:  # connection refused while binding, keep polling
            last_err = exc
        time.sleep(0.25)
    raise RuntimeError(
        "server not ready within %ss at %s; last error: %r\nlog tail:\n%s"
        % (timeout, base_url, last_err, _log_tail(log))
    )


class Api:
    """Thin requests wrapper pinned to the loopback base URL.

    All request paths given by tests are absolute app paths ("/api/..."). Only
    127.0.0.1 is ever contacted. JSON is parsed leniently; a non-JSON body is
    returned as raw .text so tests can assert on HTML/JS strings too. The
    session always carries the armed-door cookie (amendment A-5).
    """

    def __init__(self, base_url: str):
        self.base_url = base_url
        self.session = requests.Session()
        self.session.cookies.set(DOOR_COOKIE, DOOR_TOKEN)

    def url(self, path: str) -> str:
        return self.base_url + path

    def _request(self, method, path, **kw):
        kw.setdefault("timeout", 15)
        resp = self.session.request(method, self.url(path), **kw)
        return resp

    def get(self, path, **kw):
        return self._request("GET", path, **kw)

    def post(self, path, **kw):
        return self._request("POST", path, **kw)

    def delete(self, path, **kw):
        return self._request("DELETE", path, **kw)

    def get_json(self, path, **kw):
        resp = self.get(path, **kw)
        resp.raise_for_status()
        return resp.json()


# --- session-scoped server lifecycle -------------------------------------------

@pytest.fixture(scope="session")
def wfab_db() -> str:
    """The scratch DB file for the WHOLE run, resolved exactly once (the
    restart-persistence leg must point at the SAME file)."""
    return _resolve_db()


@pytest.fixture(scope="session")
def _server(wfab_db):
    """Spawn the app server exactly per the harness contract; yield its base URL.

    Teardown always terminates the process (the harness owns WFAB_DB cleanup).
    """
    app_dir = _require_app_dir()
    port = _resolve_port()
    proc, log = _spawn_server(app_dir, port, wfab_db)
    base_url = f"http://127.0.0.1:{port}"
    try:
        _wait_ready(base_url, proc, log)
        yield base_url
    finally:
        _terminate(proc)
        log.close()


@pytest.fixture(scope="session")
def base_url(_server):
    return _server


@pytest.fixture(scope="session")
def api(base_url):
    return Api(base_url)


@pytest.fixture
def spawn_server():
    """FR-11 restart-persistence leg (acceptance #9): factory spawning an EXTRA
    server process on a free loopback port against the SAME WFAB_DB file — the
    HTTP-surface equivalent of the spec's "new TestClient on the same DB file".
    Every spawned process is terminated at teardown."""
    spawned = []

    def _factory(db_path: str) -> Api:
        port = _free_port()
        proc, log = _spawn_server(_require_app_dir(), port, db_path)
        base = f"http://127.0.0.1:{port}"
        try:
            _wait_ready(base, proc, log)
        except Exception:
            _terminate(proc)
            log.close()
            raise
        spawned.append((proc, log))
        return Api(base)

    yield _factory
    for proc, log in spawned:
        _terminate(proc)
        log.close()


# --- per-test isolation via the spec's own seed/reset hook --------------------

@pytest.fixture(autouse=True)
def _reset_db(api):
    """Restore the canonical seed before every test (E8/FR-11).

    A hard 200 is required; a 403/404/5xx means the isolation hook is broken and
    the suite cannot trust any subsequent state, so it fails loudly.
    """
    resp = api.post("/api/seed/reset")
    assert resp.status_code == 200, (
        "seed/reset isolation hook must return 200; got %s: %s"
        % (resp.status_code, resp.text[:400])
    )
    yield


# --- T04 domain helpers (paths taken verbatim from spec FR-2/4/7) -------------

class Fees:
    """Client for the new /api/fees surface. Paths are exactly those the spec pins:

      FR-2  POST /api/fees/generate?month=YYYY-MM   (+ optional JSON body)
      FR-4  GET  /api/fees/expected?month=YYYY-MM   (+ optional as_of)
      FR-7  POST /api/fees/{unit_id}/{month}/mark-paid

    Every method returns the raw requests.Response so each test asserts its own
    status/body — no status is swallowed here.
    """

    def __init__(self, api):
        self.api = api

    def generate(self, month, body=None):
        return self.api.post(
            "/api/fees/generate", params={"month": month}, json=body
        )

    def expected(self, month, as_of=None):
        params = {"month": month}
        if as_of is not None:
            params["as_of"] = as_of
        return self.api.get("/api/fees/expected", params=params)

    def mark_paid(self, unit_id, month):
        return self.api.post(f"/api/fees/{unit_id}/{month}/mark-paid")


@pytest.fixture
def fees(api):
    return Fees(api)


@pytest.fixture
def seed_units(api):
    """The 36 seeded units, read back from the live server.

    Used to derive expected amounts (FR-1: round(areal_m2 * rate, 2)) from real
    inputs rather than hardcoded constants. Returns the list of unit objects.
    The size is pinned LITERALLY (spec §Data "Seed dataset is UNCHANGED (36
    units …)", amendment A-6): a mutated seed must not stay internally
    consistent inside this sealed oracle.
    """
    resp = api.get("/api/units")
    assert resp.status_code == 200, (
        "GET /api/units must be 200 on a fresh seed; got %s" % resp.status_code
    )
    data = resp.json()
    units = data["items"] if isinstance(data, dict) and "items" in data else data
    assert isinstance(units, list), (
        "seeded /api/units must return a list of units; got %r" % (data,)
    )
    assert len(units) == 36, (
        "spec §Data pins exactly 36 seeded units (UNCHANGED); got %d"
        % len(units)
    )
    return units
