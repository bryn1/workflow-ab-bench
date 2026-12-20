"""Sealed acceptance suite — harness scaffolding for benchmark task T11.

T11 = "Ärenden": case tracker with a pinned forward-only status machine on the
BRF Syrsan admin app (ADD-ON; base clone HEAD 9a9402f).

Harness contract (binding; boot/door posture copied from the sealed T04
conftest — the established mechanism, itself pinned at the pre-freeze fix pass
from the read-only reference clone at HEAD 9a9402f, rows A-1..A-9 / MC 13495):

* Configured by EXACTLY three host-provided env vars — no others are read from
  the harness:
      WFAB_APP_DIR  directory the server is launched from (the repo root, cwd)
      WFAB_PORT     TCP port the server binds (loopback only)
      WFAB_DB       scratch SQLite file for this run (BOSTADSRATT_DB)
* One server process per session, the clone-pinned boot (amendment A-5 — the
  same entry the T11 spec §Boot contract pins: "server entry python
  app/server.py run from the repo root, binding 0.0.0.0:$PORT (env PORT)"):
      cwd  = WFAB_APP_DIR (repo root)
      argv = python app/server.py
      env  PORT = WFAB_PORT, BOSTADSRATT_DB = WFAB_DB,
           SYRSAN_DOOR_TOKEN = DOOR_TOKEN (below)
  Arming the door is also what skips the DemoWriteGuard 10-writes/300 s token
  bucket (app/main.py installs it ONLY while the door token is unset; this
  suite performs far more than 10 mutations via the per-test seed/reset), and
  every client request therefore carries cookie syrsan_door = DOOR_TOKEN
  (app/door.py contract). The token is NEVER read from nor written to app code
  — it reaches the server exclusively through the spawned process env, exactly
  like the sealed T04 conftest.
* Readiness is polled against the live HTTP server for at most 30 s; failure
  is a loud RuntimeError (NEVER a skip).
* Per-test isolation: POST /api/seed/reset (spec FR-10: dev-only, 200 outside
  PUBLISH_MODE, and — the T11 extension — wipes arenden + arende_transitions
  too, seed gains no ärende rows). A hard 200 is required.
* The restart-persistence leg (FR-10 / acceptance #14) spawns an EXTRA server
  on a free loopback port against the SAME WFAB_DB file (the HTTP-surface
  equivalent of the spec's "second TestClient on the same DB file") via the
  `spawn_server` fixture; every extra process is terminated at teardown.
* Only http://127.0.0.1:<port> is ever contacted; requests + pytest only.

Everything a test EXPECTS is derived from spec.md + clarifications.md only.
Seeded roster names/units (spec §Data and seed hooks) are the only fixture
values: members "Anna Lindqvist" … "Nils Larsson", units "1/1" … "6/6".
"""
import os
import socket
import subprocess
import sys
import tempfile
import time

import pytest
import requests

# Pinned door posture (T04 mechanism; app/door.py + app/demo_guard.py at clone
# HEAD 9a9402f): door ARMED -> DemoWriteGuard skipped; every client session
# presents this cookie so the DoorGate lets the SPA and /api through.
# ASCII-only (latin-1 header encoding, T04 green-leg lesson). The server-side
# half is injected ONLY into the spawned process env below, never into app code.
DOOR_TOKEN = os.environ.get("WFAB_DOOR_TOKEN") or "wfab-t11-sealed-suite-door-token"
DOOR_COOKIE = "syrsan_door"

# FR-8 rank table — THE business rule, byte-exact Swedish words from the spec.
STATUS_ORDER = ["öppen", "under-arbete", "åtgärdat", "avslutad"]
RANK = {s: i + 1 for i, s in enumerate(STATUS_ORDER)}
LEGAL_ARROWS = [(a, b) for a in STATUS_ORDER for b in STATUS_ORDER if RANK[b] > RANK[a]]
ILLEGAL_ARROWS = [(a, b) for a in STATUS_ORDER for b in STATUS_ORDER if RANK[b] <= RANK[a]]

# The nine pinned column keys (FR-1 / FR-4 / Q3).
ARENDE_KEYS = {"id", "rubrik", "beskrivning", "typ", "status", "ansvarig",
               "enhet", "prioritet", "forefallodatum"}
TRANSITION_KEYS = {"id", "arende_id", "datum", "fran", "till", "av"}

MSG_422_PREFIX = "Value error, "  # pydantic v2 wraps validator messages; see _msg_pinned


def _msg_pinned(resp, expected):
    """True iff resp is a 422 whose pydantic-default detail LIST carries a
    `msg` equal to the byte-pinned string — accepting exactly the two shapes
    the pinned fastapi/pydantic versions legitimately produce for a validator
    ValueError: the bare message, or the framework's "Value error, " + message
    wrapper (the r_tx.py `datum` validator mirrors the same wording; the pin is
    the WORDING, the prefix is a framework artifact)."""
    if resp.status_code != 422:
        return False
    try:
        detail = resp.json()["detail"]
    except Exception:
        return False
    if not isinstance(detail, list):
        return False
    msgs = [d.get("msg", "") for d in detail if isinstance(d, dict)]
    return expected in msgs or (MSG_422_PREFIX + expected) in msgs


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
    fd, path = tempfile.mkstemp(prefix="wfab_t11_", suffix=".db")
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
    # The feature runs in the app's normal (non-PUBLISH) posture so the
    # seed/reset hook answers 200 (E10: reset's 403-under-PUBLISH_MODE is a
    # separate, unchanged posture not under test here — spec §Boot contract).
    env.pop("PUBLISH_MODE", None)
    env.pop("BOSTADSRATT_PUBLISH_MODE", None)

    log = tempfile.NamedTemporaryFile(
        mode="w+b", prefix="wfab_t11_server_", suffix=".log", delete=False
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

    All request paths given by tests are absolute app paths ("/api/..."; the
    "ö" in /api/arenden/förfallna is UTF-8 percent-encoded by requests). Only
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

    def put(self, path, **kw):
        return self._request("PUT", path, **kw)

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
    """FR-10 persistence leg (acceptance #14): factory spawning an EXTRA server
    process on a free loopback port against the SAME WFAB_DB file — the
    HTTP-surface equivalent of the spec's "second TestClient on the same DB
    file". Every spawned process is terminated at teardown."""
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
    """Restore the canonical seed before every test (FR-10 / E10).

    FR-10 pins that the hook ALSO wipes both new tables (arenden +
    arende_transitions) and that the seed gains no ärende rows — this is the
    suite's own isolation hook and doubles as the first observable of the
    feature. A hard 200 is required; a 403/404/5xx means the isolation hook is
    broken and the suite cannot trust any subsequent state, so it fails loudly.
    """
    resp = api.post("/api/seed/reset")
    assert resp.status_code == 200, (
        "seed/reset isolation hook must return 200; got %s: %s"
        % (resp.status_code, resp.text[:400])
    )
    yield


# --- T11 domain helpers (paths taken verbatim from spec FR-2..FR-7) ----------

class Arenden:
    """Client for the new /api/arenden surface. Paths are exactly those the
    spec pins (FR-4's förfallna path byte-included). Every method returns the
    raw requests.Response so each test asserts its own status/body — no status
    is swallowed here.
    """

    def __init__(self, api):
        self.api = api

    def create(self, body):
        return self.api.post("/api/arenden", json=body)

    def list(self, **params):
        return self.api.get("/api/arenden", params=params or None)

    def forfallna(self, **params):
        return self.api.get("/api/arenden/förfallna", params=params or None)

    def detail(self, aid):
        return self.api.get(f"/api/arenden/{aid}")

    def status(self, aid, body):
        return self.api.post(f"/api/arenden/{aid}/status", json=body)

    def delete(self, aid):
        return self.api.delete(f"/api/arenden/{aid}")


@pytest.fixture
def arenden(api):
    return Arenden(api)


@pytest.fixture
def mk(arenden):
    """Factory: create an ärende, hard-assert 201, return the full detail
    object. Defaults follow the spec §Data roster (valid seeded member/unit)."""
    def _mk(**over):
        body = {"rubrik": "Testärende", "typ": "fel"}
        body.update(over)
        resp = arenden.create(body)
        assert resp.status_code == 201, (
            "fixture create must 201 per FR-2; got %s: %s"
            % (resp.status_code, resp.text[:400]))
        return resp.json()
    return _mk


@pytest.fixture
def to_status(arenden):
    """Move an ärende legally (forward only — the fixture never hides a 409):
    hard-assert 200 and return the response JSON."""
    def _go(aid, till, av="Styrelsen"):
        resp = arenden.status(aid, {"till": till, "av": av})
        assert resp.status_code == 200, (
            "fixture move %s -> %s must be legal per FR-8; got %s: %s"
            % (aid, till, resp.status_code, resp.text[:400]))
        return resp.json()
    return _go
