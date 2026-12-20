"""Sealed acceptance suite — harness scaffolding for benchmark task T13.

T13 = EV laddningssessioner, pris per kWh och månadsv-statistik
("Laddstolpar", add-on) on the BRF Syrsan admin app.

Harness contract (binding; the boot command, port env and door posture are
pinned from the read-only reference clone at HEAD 9a9402f — spec §Boot
contract — and mirror the already-sealed T04 suite's mechanism verbatim):

* The suite is configured by EXACTLY three host-provided env vars — no others
  are read from the harness:
      WFAB_APP_DIR  directory the server is launched from (the repo root, cwd)
      WFAB_PORT     TCP port the server binds (loopback only)
      WFAB_DB       scratch SQLite file for this run (BOSTADSRATT_DB)
* A single server process is spawned once per session with the boot command
  pinned by spec §Boot contract:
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
  (laddning tables start EMPTY on a fresh seed — spec §Data and seed hooks.)
* Readiness is polled against the live HTTP server for at most 30s; failure is
  a loud RuntimeError (NEVER a skip).
* Per-test isolation uses the spec's own hook, POST /api/seed/reset (FR-8),
  which restores the canonical 36-unit seed, wipes laddstolpar +
  laddningssessioner and resets laddning_pris to "2.50" (in this
  non-PUBLISH_MODE posture it answers 200; r_import.py seed_reset).
* The restart-persistence leg (FR-8 / acceptance #11) spawns an EXTRA server
  on a free loopback port against the SAME WFAB_DB file via the `spawn_server`
  fixture; every extra process is terminated at teardown.
* Only http://127.0.0.1:<port> is ever contacted; requests + pytest only.

Everything a test EXPECTS is derived from spec.md/clarifications.md only
(the spec is self-contained: boot contract, seeded unit roster, error strings
and the Worked example are all pinned in the spec body).
"""
import os
import socket
import subprocess
import sys
import tempfile
import time

import pytest
import requests

# Pinned door posture (spec §Boot contract; app/door.py + app/demo_guard.py at
# clone HEAD 9a9402f): door ARMED -> DemoWriteGuard skipped; every client
# session presents this cookie so the DoorGate lets the SPA and /api through.
DOOR_TOKEN = "wfab-sealed-suite-door-token"  # ASCII-only: latin-1 header encoding (T04 lesson)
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
    fd, path = tempfile.mkstemp(prefix="wfab_t13_", suffix=".db")
    os.close(fd)
    return path


# --- server process helpers (shared by the session server and the            ---
# --- restart-persistence leg) --------------------------------------------------

def _spawn_server(app_dir: str, port: int, db_path: str):
    """Popen the spec-pinned boot: `python app/server.py` from the repo root
    with PORT + BOSTADSRATT_DB + the armed door token. Returns (proc, log)."""
    env = dict(os.environ)
    env["PORT"] = str(port)
    env["BOSTADSRATT_DB"] = db_path
    env["SYRSAN_DOOR_TOKEN"] = DOOR_TOKEN
    # The suite runs in the app's normal (non-PUBLISH) posture so the seed/reset
    # hook answers 200 (FR-8: reset's 403-under-PUBLISH_MODE is a separate,
    # unchanged posture not under test here).
    env.pop("PUBLISH_MODE", None)
    env.pop("BOSTADSRATT_PUBLISH_MODE", None)

    log = tempfile.NamedTemporaryFile(
        mode="w+b", prefix="wfab_t13_server_", suffix=".log", delete=False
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

    All request paths given by tests are absolute app paths ("/api/...", "/js/…").
    Only 127.0.0.1 is ever contacted. JSON is parsed leniently; a non-JSON body
    is returned as raw .text so tests can assert on HTML/JS strings too. The
    session always carries the armed-door cookie (spec §Boot contract).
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


@pytest.fixture(scope="session")
def spawn_server():
    """FR-8 persistence leg (acceptance #11): factory spawning an EXTRA server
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
    """Restore the canonical seed before every test (FR-8).

    A hard 200 is required; a 403/404/5xx means the isolation hook is broken and
    the suite cannot trust any subsequent state, so it fails loudly.
    """
    resp = api.post("/api/seed/reset")
    assert resp.status_code == 200, (
        "seed/reset isolation hook must return 200; got %s: %s"
        % (resp.status_code, resp.text[:400])
    )
    yield


# --- T13 domain helpers (paths + Swedish strings verbatim from spec.md) ------
# The `detail` strings below are copied BYTE-EXACT from spec.md (FR-2..FR-7 /
# acceptance surface); the en dash in the nummer message (U+2013) included.

MSG_PRIS = "pris_kr_per_kwh måste vara en positiv sträng med två decimaler"
MSG_NUMMER = "nummer måste vara en sträng på 1–64 tecken"
MSG_ENHET_ID = "enhet_id måste vara ett heltal eller null"
MSG_IDS = "stolpe_id och enhet_id måste vara heltal"
MSG_START = "start måste vara YYYY-MM-DDTHH:MM"
MSG_SLUT = "slut måste vara YYYY-MM-DDTHH:MM"
MSG_KWH = "forbrugt_kwh måste vara en sträng med två decimaler"
MSG_STOLPE_404 = "laddstolpe finns inte"
MSG_ENHET_404 = "enheten finns inte"
MSG_BACKWARDS = "slut får inte ligga före start"
MSG_OVERLAP = "laddstolpen är upptagen under den tidsperioden"
MSG_SESSION_404 = "laddningssession finns inte"
MSG_MANAD = "manad måste vara YYYY-MM"


def msg_stolpe_dup(nummer: str) -> str:
    # FR-4 step 4: {nummer} is the body's value inserted verbatim.
    return f"laddstolpe med nummer {nummer} finns redan"


class Lad:
    """Client for the new /api/laddning surface (spec FR-3..FR-7).

    Paths are exactly those the spec pins. Every method returns the raw
    requests.Response so each test asserts its own status/body — no status is
    swallowed here. Body-building helpers take/allow EXACTLY the spec keys;
    negative tests build dicts directly to control key presence/type.
    """

    PRIS = "/api/laddning/pris"
    STOLPAR = "/api/laddning/stolpar"
    SESSIONS = "/api/laddning/sessions"
    STATISTIK = "/api/laddning/statistik"

    def __init__(self, api):
        self.api = api

    # --- pris (FR-3) ---
    def pris_get(self):
        return self.api.get(self.PRIS)

    def pris_post(self, value):
        """POST a raw JSON value under the pinned key (value may be any JSON
        type incl. non-string, to exercise the FR-2 shape rule)."""
        return self.api.post(self.PRIS, json={"pris_kr_per_kwh": value})

    def pris_post_bare(self, body):
        """POST a fully built body dict (e.g. missing key)."""
        return self.api.post(self.PRIS, json=body)

    # --- stolpar (FR-4) ---
    def stolpar_get(self):
        return self.api.get(self.STOLPAR)

    def stolpe_post(self, body):
        return self.api.post(self.STOLPAR, json=body)

    def stolpe_create(self, nummer, enhet_id=None):
        return self.stolpe_post({"nummer": nummer, "enhet_id": enhet_id})

    # --- sessions (FR-5/FR-6) ---
    def sessions_get(self):
        return self.api.get(self.SESSIONS)

    def session_post(self, body):
        return self.api.post(self.SESSIONS, json=body)

    def session_create(self, stolpe_id, enhet_id, start, slut, kwh):
        return self.session_post({
            "stolpe_id": stolpe_id, "enhet_id": enhet_id,
            "start": start, "slut": slut, "forbrugt_kwh": kwh,
        })

    def session_delete(self, sid):
        return self.api.delete(f"{self.SESSIONS}/{sid}")

    # --- statistik (FR-7) ---
    def statistik(self, manad=None, raw=None):
        """GET statistik. Pass manad as the query value (any string, incl.
        malformed — no client-side filtering), or raw=<query string> to control
        presence/absence of the manad key exactly."""
        if raw is not None:
            return self.api.get(f"{self.STATISTIK}?{raw}")
        return self.api.get(self.STATISTIK, params={"manad": manad})

    # --- canonical Worked example builder (spec §Worked example) ---
    def worked_scenario(self):
        """Create stolpe 1 (P1, null), stolpe 2 (P2, unit 1) and the three
        February-2026 sessions S1/S2/S3 at the default price "2.50". Returns
        {"stolpar": [..], "sessions": [S1, S2, S3]} (created objects)."""
        p1 = self.stolpe_create("P1", None)
        assert p1.status_code == 201, p1.text
        p2 = self.stolpe_create("P2", 1)
        assert p2.status_code == 201, p2.text
        s1 = self.session_create(1, 1, "2026-02-01T18:00",
                                 "2026-02-01T20:00", "0.75").json()
        assert s1.get("id"), s1
        s2 = self.session_create(1, 1, "2026-02-01T20:00",
                                 "2026-02-02T06:30", "12.00").json()
        s3 = self.session_create(2, 2, "2026-02-03T08:15",
                                 "2026-02-03T16:45", "1.25").json()
        # re-fetch to assert the POSTs actually stored (raise loudly otherwise)
        items = self.sessions_get().json()["items"]
        assert [it["id"] for it in items] == [s1["id"], s2["id"], s3["id"]], items
        return {"stolpar": [p1.json(), p2.json()], "sessions": [s1, s2, s3]}


@pytest.fixture
def lad(api):
    return Lad(api)


# --- zero-transaction guard snapshot (FR-1, mirrors the T04 suite idiom) -----
# Rows pinned by acceptance leg 10: GET /api/transactions (ar=2024, ar=2025,
# kategori=avgift, no filter) + GET /api/redovisning/2024 + /api/redovisning/
# 2023 (seeded bokslut years, clone db.py seed; raw response text = byte
# comparison per spec "byte-identical to before").
_SNAPSHOT_ROWS = (
    ("/api/transactions", None),
    ("/api/transactions", {"ar": "2024"}),
    ("/api/transactions", {"ar": "2025"}),
    ("/api/transactions", {"ar": "2024", "kategori": "avgift"}),
    ("/api/redovisning/2024", None),
    ("/api/redovisning/2023", None),
)


@pytest.fixture
def tx_snapshot(api):
    """Factory fixture: call it to capture the byte-comparable bokföring state
    the FR-1 guard pins (raw response texts of the acceptance-leg-10 rows)."""
    from urllib.parse import urlencode

    def _snap():
        snaps = {}
        for path, params in _SNAPSHOT_ROWS:
            r = api.get(path, params=params)
            key = path + ("?" + urlencode(params) if params else "")
            assert r.status_code == 200, (key, r.status_code, r.text[:300])
            snaps[key] = r.text
        return snaps

    return _snap
