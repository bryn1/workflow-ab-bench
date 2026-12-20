"""Sealed acceptance suite — harness scaffolding for benchmark task T14.

T14 = Uthyrning av gemensamma utrymmen (common-space booking, half-open
[start, slut) conflict rule) on the BRF Syrsan admin app.

Harness contract (binding; the boot command, port env and door posture are the
CLONE pins mirrored from the frozen T03/T04 posture — spec §Boot contract and
§Context, HEAD 9a9402f):

* The suite is configured by EXACTLY three host-provided env vars — no others
  are read from the harness:
      WFAB_APP_DIR  directory the server is launched from (the repo root, cwd)
      WFAB_PORT     TCP port the server binds (loopback only)
      WFAB_DB       scratch SQLite file for this run (BOSTADSRATT_DB)
* A single server process is spawned once per session:
      cwd  = WFAB_APP_DIR (the repo root)
      argv = python app/server.py            (spec §Boot contract: entry pinned)
      env  PORT = WFAB_PORT, BOSTADSRATT_DB = WFAB_DB,
           SYRSAN_DOOR_TOKEN = DOOR_TOKEN (below)
  Arming the door is also what skips the demo write-guard (spec §Context:
  DemoWriteGuard's 10-writes/300 s bucket applies only while the door is UNSET;
  this suite performs far more mutations than 10 between seeds). This mirrors
  the app's own tests/conftest.py "collection posture". Every request therefore
  carries the door cookie syrsan_door = DOOR_TOKEN (app/door.py contract); the
  door leg of acceptance #17 asserts the 401 door page for COOKIELESS requests.
* Readiness is polled against the live HTTP server for at most 30 s; failure is
  a loud RuntimeError (NEVER a skip).
* Per-test isolation uses the spec's own hook, POST /api/seed/reset (§Data and
  seed hooks / FR-11: it additionally clears utrymmen + bokningar; PUBLISH_MODE
  unset → it answers 200).
* The restart-persistence leg (FR-11 / acceptance #15) spawns an EXTRA server
  on a free loopback port against the SAME WFAB_DB file via `spawn_server`.
* Only http://127.0.0.1:<port> is ever contacted; requests + pytest only.
* Determinism (P-10): every leg passes as_of / fran / till / manad explicitly;
  no sealed leg depends on the wall clock.

Everything a test EXPECTS is derived from spec.md/clarifications.md only
(t14_pins.py mirrors the spec's verbatim Swedish strings); inputs are read back
from the live server, never hardcoded from the implementation.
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
# ASCII token for latin-1 header safety — the frozen T03/T04 lesson): door ARMED
# → DemoWriteGuard skipped; every client session presents this cookie.
DOOR_TOKEN = "wfab-sealed-suite-door-token"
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
    fd, path = tempfile.mkstemp(prefix="wfab_t14_", suffix=".db")
    os.close(fd)
    return path


# --- server process helpers (session server + restart-persistence leg) -------

def _spawn_server(app_dir: str, port: int, db_path: str):
    """Popen the pinned boot: `python app/server.py` from the repo root with
    PORT + BOSTADSRATT_DB + the armed door token. Returns (proc, log)."""
    env = dict(os.environ)
    env["PORT"] = str(port)
    env["BOSTADSRATT_DB"] = db_path
    env["SYRSAN_DOOR_TOKEN"] = DOOR_TOKEN
    # Non-PUBLISH posture so the seed/reset isolation hook answers 200 (§Boot
    # contract: "PUBLISH_MODE unset so POST /api/seed/reset answers 200").
    env.pop("PUBLISH_MODE", None)
    env.pop("BOSTADSRATT_PUBLISH_MODE", None)

    log = tempfile.NamedTemporaryFile(
        mode="w+b", prefix="wfab_t14_server_", suffix=".log", delete=False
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


def force_utf8(resp):
    """Swedish strings are pinned BYTE-EXACT (spec §Context): force UTF-8 when
    the response names no charset, so a text/plain/HTML body cannot arrive
    ISO-8859-1-decoded and mojibake a byte-correct Swedish assert into a false
    red (the frozen T03 posture)."""
    if "charset" not in resp.headers.get("content-type", ""):
        resp.encoding = "utf-8"
    return resp


class Api:
    """Thin requests wrapper pinned to the loopback base URL.

    All request paths given by tests are absolute app paths ("/api/...", "/",
    "/js/..."). Only 127.0.0.1 is ever contacted. Non-JSON bodies come back as
    raw .text so tests can assert on HTML/JS strings too. The session always
    carries the armed-door cookie; the door leg uses `cookieless()`.
    """

    def __init__(self, base_url: str):
        self.base_url = base_url
        self.session = requests.Session()
        self.session.cookies.set(DOOR_COOKIE, DOOR_TOKEN)

    def url(self, path: str) -> str:
        return self.base_url + path

    def _request(self, method, path, **kw):
        kw.setdefault("timeout", 15)
        return force_utf8(self.session.request(method, self.url(path), **kw))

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

    def cookieless(self, path, method="GET", **kw):
        """One request WITHOUT the door cookie (acceptance #17 door leg)."""
        kw.setdefault("timeout", 15)
        return force_utf8(requests.request(method, self.url(path), **kw))


# --- session-scoped server lifecycle -------------------------------------------

@pytest.fixture(scope="session")
def wfab_db() -> str:
    """The scratch DB file for the WHOLE run, resolved exactly once (the
    restart-persistence leg must point at the SAME file)."""
    return _resolve_db()


@pytest.fixture(scope="session")
def _server(wfab_db):
    """Spawn the app server exactly per the harness contract; yield its base URL."""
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
    """FR-11 restart-persistence leg (acceptance #15): factory spawning an EXTRA
    server process on a free loopback port against the SAME WFAB_DB file — the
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
    """Restore the canonical seed before every test (§Data and seed hooks /
    FR-11: reset additionally deletes every bokningar then utrymmen row — the
    T14 legs below verify that consequence, acceptance #15). A hard 200 is
    required; a 403/404/5xx means the isolation hook is broken and no
    subsequent state can be trusted, so it fails loudly."""
    resp = api.post("/api/seed/reset")
    assert resp.status_code == 200, (
        "seed/reset isolation hook must return 200; got %s: %s"
        % (resp.status_code, resp.text[:400])
    )
    yield


# --- T14 domain client (paths are exactly those spec FR-2..FR-7 pins) --------

class Uthyrning:
    """Client for the new /api/uthyrning surface (spec FR-2..FR-7):

      FR-2  GET/POST   /api/uthyrning/utrymmen
      FR-3  DELETE     /api/uthyrning/utrymmen/{id}?as_of=…
      FR-4  GET/POST   /api/uthyrning/bokningar
      FR-5  PATCH      /api/uthyrning/bokningar/{id}/status
      FR-6  GET        /api/uthyrning?fran=…&till=…
      FR-7  GET        /api/uthyrning/statistik?manad=…

    Every method returns the raw requests.Response so each test asserts its own
    status/body — no status is swallowed here. The *_ok helpers assert the
    spec-pinned success code and return the parsed row, to keep setup readable;
    they are setup-only, never the assertion under test.
    """

    def __init__(self, api):
        self.api = api

    # --- utrymmen (FR-2/FR-3) ---
    def utrymmen(self):
        return self.api.get("/api/uthyrning/utrymmen")

    def post_utrymme(self, body):
        return self.api.post("/api/uthyrning/utrymmen", json=body)

    def utrymme_ok(self, namn, typ="samlingslokal", max_deltagare=60):
        r = self.post_utrymme({"namn": namn, "typ": typ, "max_deltagare": max_deltagare})
        assert r.status_code == 201, (r.status_code, r.text[:300])
        return r.json()

    def delete_utrymme(self, uid, as_of=None):
        params = {"as_of": as_of} if as_of is not None else None
        return self.api.delete(f"/api/uthyrning/utrymmen/{uid}", params=params)

    # --- bokningar (FR-4/FR-5) ---
    def bokningar(self):
        return self.api.get("/api/uthyrning/bokningar")

    def post_bokning(self, body):
        return self.api.post("/api/uthyrning/bokningar", json=body)

    def bokning_ok(self, utrymme_id, kontaktperson, start, slut, deltagare, **extra):
        body = {"utrymme_id": utrymme_id, "kontaktperson": kontaktperson,
                "start": start, "slut": slut, "deltagare": deltagare}
        body.update(extra)
        r = self.post_bokning(body)
        assert r.status_code == 201, (r.status_code, r.text[:300])
        return r.json()

    def patch_status(self, bokning_id, status):
        return self.api.patch(f"/api/uthyrning/bokningar/{bokning_id}/status",
                              json={"status": status})

    # --- kalender + statistik (FR-6/FR-7) ---
    def calendar(self, fran, till):
        return self.api.get("/api/uthyrning", params={"fran": fran, "till": till})

    def statistik(self, manad):
        return self.api.get("/api/uthyrning/statistik", params={"manad": manad})


@pytest.fixture
def uth(api):
    return Uthyrning(api)
