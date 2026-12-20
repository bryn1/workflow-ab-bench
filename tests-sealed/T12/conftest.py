"""SEALED acceptance suite — harness scaffolding for benchmark task T12.

T12 = insurance log + per-year statistics ("Försäkring och skador") on the
BRF Syrsan admin app. ADD-ON task on the read-only clone at HEAD 9a9402f.

Harness contract (binding; the boot posture mirrors the frozen T03/T04
conftest idiom, pinned from the clone at HEAD 9a9402f — spec.md §Boot
contract, a mirror of the frozen T03/T04 posture):

* Configured by EXACTLY three host-provided env vars:
      WFAB_APP_DIR  directory the server is launched from (the repo root, cwd)
      WFAB_PORT     TCP port the server binds (loopback only)
      WFAB_DB       scratch SQLite file for this run (BOSTADSRATT_DB)
* One server process per session, boot pinned by §Boot contract:
      cwd  = WFAB_APP_DIR (repo root)
      argv = python app/server.py
      env  PORT = WFAB_PORT, BOSTADSRATT_DB = WFAB_DB,
           SYRSAN_DOOR_TOKEN = DOOR_TOKEN
  Arming the door is also what skips the DemoWriteGuard (10 writes/300 s on
  every mutating request while the door is UNSET — app/main.py; this suite
  performs far more than 10 mutations). Every request carries the door
  cookie syrsan_door = DOOR_TOKEN (app/door.py contract). PUBLISH_MODE stays
  unset so POST /api/seed/reset answers 200 (§Boot contract + FR-11).
* Readiness is polled against the live HTTP server for at most 30 s; failure
  is a loud RuntimeError (NEVER a skip).
* Per-test isolation: POST /api/seed/reset before every test (FR-1/FR-11 —
  the reset additionally wipes skador then policies; a fresh seed leaves both
  new tables empty).
* The restart-persistence leg (FR-11 / acceptance #13) spawns an EXTRA server
  on a free loopback port against the SAME WFAB_DB file via `spawn_server`.
* Only http://127.0.0.1:<port> is ever contacted; requests + pytest only.

Everything a test EXPECTS is derived from spec.md + clarifications.md only;
the money legs assert EXACT integers (öre discipline, Q8 — no float
tolerance anywhere).
"""
import os
import socket
import subprocess
import sys
import tempfile
import time

import pytest
import requests

# Pinned door posture (clone HEAD 9a9402f, app/door.py + app/demo_guard.py;
# same constant as the T03/T04 sealed suites): door ARMED -> DemoWriteGuard
# skipped; every client session presents this cookie.
DOOR_TOKEN = "wfab-sealed-suite-door-token"  # ASCII-only: latin-1 header encoding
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
    return _free_port()


def _resolve_db() -> str:
    raw = os.environ.get("WFAB_DB")
    if raw:
        return raw
    fd, path = tempfile.mkstemp(prefix="wfab_t12_", suffix=".db")
    os.close(fd)
    return path


# --- server process helpers (session server + restart-persistence leg) -------

def _spawn_server(app_dir: str, port: int, db_path: str):
    """Boot per §Boot contract: `python app/server.py` from the repo root with
    PORT + BOSTADSRATT_DB + the armed door token. Returns (proc, log)."""
    env = dict(os.environ)
    env["PORT"] = str(port)
    env["BOSTADSRATT_DB"] = db_path
    env["SYRSAN_DOOR_TOKEN"] = DOOR_TOKEN
    env.pop("PUBLISH_MODE", None)
    env.pop("BOSTADSRATT_PUBLISH_MODE", None)

    log = tempfile.NamedTemporaryFile(
        mode="w+b", prefix="wfab_t12_server_", suffix=".log", delete=False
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

    All paths given by tests are absolute app paths ("/api/...", "/js/...").
    Only 127.0.0.1 is ever contacted. Bodies are sent as JSON when `json=` is
    given; raw .text stays available for HTML/JS string assertions. The
    session carries the armed-door cookie.
    """

    def __init__(self, base_url: str):
        self.base_url = base_url
        self.session = requests.Session()
        self.session.cookies.set(DOOR_COOKIE, DOOR_TOKEN)

    def url(self, path: str) -> str:
        return self.base_url + path

    def _request(self, method, path, **kw):
        kw.setdefault("timeout", 15)
        return self.session.request(method, self.url(path), **kw)

    def get(self, path, **kw):
        return self._request("GET", path, **kw)

    def post(self, path, **kw):
        return self._request("POST", path, **kw)

    def put(self, path, **kw):
        return self._request("PUT", path, **kw)

    def patch(self, path, **kw):
        return self._request("PATCH", path, **kw)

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


@pytest.fixture(scope="session")
def app_dir():
    """The app checkout root — for the FR-12 docs leg (T03 idiom: docs/
    ARCHITECTURE.md is a repo file, not an HTTP-served one)."""
    return _require_app_dir()


@pytest.fixture
def spawn_server():
    """FR-11 restart-persistence leg (acceptance #13): factory spawning an
    EXTRA server on a free loopback port against the SAME WFAB_DB file — the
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
    """FR-1/FR-11: restore the canonical seed before every test — both new
    tables empty (spec §Data and seed hooks: "New tables start EMPTY")."""
    resp = api.post("/api/seed/reset")
    assert resp.status_code == 200, (
        "seed/reset isolation hook must return 200 (PUBLISH_MODE unset); got "
        "%s: %s" % (resp.status_code, resp.text[:400])
    )
    yield


# --- T12 domain helper (paths taken verbatim from spec FR-2..FR-7) -----------

class Forsakring:
    """Client for the new /api/forsakringar surface. Paths and message
    expectations are exactly those the spec pins; every method returns the raw
    requests.Response so each test asserts its own status/body — no status is
    swallowed here. Bodies are passed through verbatim (tests exercise exact
    validation-order and missing-key cases)."""

    def __init__(self, api):
        self.api = api

    # policies (FR-2 / FR-3)
    def list_policies(self):
        return self.api.get("/api/forsakringar/policies")

    def create_policy(self, body):
        return self.api.post("/api/forsakringar/policies", json=body)

    def update_policy(self, pid, body):
        return self.api.put(f"/api/forsakringar/policies/{pid}", json=body)

    def delete_policy(self, pid):
        return self.api.delete(f"/api/forsakringar/policies/{pid}")

    # skador (FR-4 / FR-5 / FR-6)
    def list_skador(self):
        return self.api.get("/api/forsakringar/skador")

    def create_skada(self, body):
        return self.api.post("/api/forsakringar/skador", json=body)

    def update_skada(self, sid, body):
        return self.api.put(f"/api/forsakringar/skador/{sid}", json=body)

    def delete_skada(self, sid):
        return self.api.delete(f"/api/forsakringar/skador/{sid}")

    def patch_status(self, sid, word):
        return self.api.patch(f"/api/forsakringar/skador/{sid}/status",
                              json={"status": word})

    # statistics (FR-7)
    def statistik(self, ar):
        return self.api.get(f"/api/forsakringar/statistik/{ar}")


@pytest.fixture
def fx(api):
    return Forsakring(api)


# --- spec §FR-8 worked-example constants (contractual numbers) ---------------
# Policy A: 2025-03-15..2026-09-30, 25000 öre/mån.
# Policy B: 2024-01-01..2024-02-29, 10000 öre/mån (leap-year end).
# Policy C: 2025-06-01..2025-08-31, 30000 öre/mån (overlaps A jun–aug).

POLICY_A = {"bolag": "Folksam", "polisnummer": "SYRS-A-1",
            "start": "2025-03-15", "slut": "2026-09-30", "premie_manad_ore": 25000}
POLICY_B = {"bolag": "Länsförsäkringar", "polisnummer": "SYRS-B-2",
            "start": "2024-01-01", "slut": "2024-02-29", "premie_manad_ore": 10000}
POLICY_C = {"bolag": "Trygg-Hansa", "polisnummer": "SYRS-C-3",
            "start": "2025-06-01", "slut": "2025-08-31", "premie_manad_ore": 30000}

POLICY_KEYS = {"id", "bolag", "polisnummer", "start", "slut", "premie_manad_ore"}
SKADA_KEYS = {"id", "anmald", "beskrivning", "unit_id", "policy_id", "status",
              "sjalvrisk_ore", "utbetalning_ore"}
STATISTIK_KEYS = {"ar", "antal_skador", "summa_utbetalning_ore", "premie_ore"}
