"""Sealed acceptance suite — harness scaffolding for benchmark task T10.

T10 = parking register + ordered waiting queue ("Parkeringsplatser och kö")
on the BRF Syrsan admin app.

Harness contract (binding, per the authoring brief; the launch command, port
env and door posture are the clone pins at HEAD 9a9402f, identical to the
pre-frozen T03/T04 idiom — reused verbatim from tests-sealed/T04/conftest.py):

* The suite is configured by EXACTLY three host-provided env vars — no others
  are read from the harness:
      WFAB_APP_DIR  directory the server is launched from (the repo root, cwd)
      WFAB_PORT     TCP port the server binds (loopback only)
      WFAB_DB       scratch SQLite file for this run (BOSTADSRATT_DB)
* A single server process is spawned once per session:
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
* Readiness is polled against the live HTTP server for at most 30s; failure is
  a loud RuntimeError (NEVER a skip).
* Per-test isolation uses the spec's own hook, POST /api/seed/reset (FR-11/
  E9), which restores the canonical 36-unit seed and (per T10 FR-11) also
  wipes the two parking tables. In this non-PUBLISH_MODE posture it answers
  200; the 403-under-PUBLISH_MODE posture is unchanged and not under test.
* The restart-persistence leg (FR-11 / acceptance #13) spawns an EXTRA server
  on a free loopback port against the SAME WFAB_DB file via the `spawn_server`
  fixture; every extra process is terminated at teardown.
* Only http://127.0.0.1:<port> is ever contacted; requests + pytest only.

Everything a test EXPECTS is derived from corpus-draft/T10/spec.md +
clarifications.md only; unit ids are resolved by beteckning via
GET /api/units, never hardcoded.
"""
import datetime
import os
import re
import socket
import subprocess
import sys
import tempfile
import time

import pytest
import requests

# Pinned door posture (clone HEAD 9a9402f: app/door.py + app/demo_guard.py):
# door ARMED -> DemoWriteGuard skipped; every client session presents this
# cookie so the DoorGate lets the SPA and /api through. Never hardcoded in a
# test file — tests only ever go through the Api session below.
DOOR_TOKEN = "wfab-sealed-suite-door-token"  # ASCII-only: latin-1 header encoding (T04 green-leg lesson)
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
    fd, path = tempfile.mkstemp(prefix="wfab_t10_", suffix=".db")
    os.close(fd)
    return path


# --- server process helpers (shared by the session server and the            ---
# --- restart-persistence leg) --------------------------------------------------

def _spawn_server(app_dir: str, port: int, db_path: str):
    """Popen the pinned boot: `python app/server.py` from the repo root with
    PORT + BOSTADSRATT_DB + the armed door token. Returns (proc, log)."""
    env = dict(os.environ)
    env["PORT"] = str(port)
    env["BOSTADSRATT_DB"] = db_path
    env["SYRSAN_DOOR_TOKEN"] = DOOR_TOKEN
    # Follow-up mutations run in the app's normal (non-PUBLISH) posture so the
    # seed/reset hook answers 200 (E9: reset's 403-under-PUBLISH_MODE is a
    # separate, unchanged posture not under test here).
    env.pop("PUBLISH_MODE", None)
    env.pop("BOSTADSRATT_PUBLISH_MODE", None)

    log = tempfile.NamedTemporaryFile(
        mode="w+b", prefix="wfab_t10_server_", suffix=".log", delete=False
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

    All request paths given by tests are absolute app paths ("/api/...",
    "/js/..."). Only 127.0.0.1 is ever contacted. JSON is parsed leniently; a
    non-JSON body is returned as raw .text so tests can assert on HTML/JS
    strings too. The session always carries the armed-door cookie.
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
    """FR-11 restart-persistence leg (acceptance #13): factory spawning an
    EXTRA server process on a free loopback port against the SAME WFAB_DB file
    — the HTTP-surface equivalent of the spec's "new TestClient on the same DB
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
    """Restore the canonical seed before every test (FR-11/E9).

    A hard 200 is required; a 403/404/5xx means the isolation hook is broken and
    the suite cannot trust any subsequent state, so it fails loudly.
    """
    resp = api.post("/api/seed/reset")
    assert resp.status_code == 200, (
        "seed/reset isolation hook must return 200; got %s: %s"
        % (resp.status_code, resp.text[:400])
    )
    yield


# --- T10 domain helpers (paths taken verbatim from the spec's endpoint table) --

class Park:
    """Client for the new /api/parkering surface. Paths are exactly those the
    spec pins (FR-1..FR-10):

      GET    /api/parkering/platser
      POST   /api/parkering/platser
      DELETE /api/parkering/platser/{id}
      GET    /api/parkering/ko            (+ optional ?yta=)
      POST   /api/parkering/ko
      DELETE /api/parkering/ko/{id}
      POST   /api/parkering/erbjudanden
      POST   /api/parkering/erbjudanden/{plats_id}/accept
      POST   /api/parkering/erbjudanden/{plats_id}/tacka-nej
      GET    /api/parkering/statistik     (+ optional ?as_of=)

    Every method returns the raw requests.Response so each test asserts its own
    status/body — no status is swallowed here.
    """

    def __init__(self, api):
        self.api = api

    def plats(self):
        return self.api.get("/api/parkering/platser")

    def create_plats(self, nummer, yta="bil", manadsavgift_ore=25000):
        return self.api.post("/api/parkering/platser", json={
            "nummer": nummer, "yta": yta,
            "manadsavgift_ore": manadsavgift_ore})

    def delete_plats(self, plats_id):
        return self.api.delete(f"/api/parkering/platser/{plats_id}")

    def ko(self, yta=None):
        params = {"yta": yta} if yta is not None else None
        return self.api.get("/api/parkering/ko", params=params)

    def join(self, unit_id, yta, anmald_datum):
        return self.api.post("/api/parkering/ko", json={
            "unit_id": unit_id, "yta": yta, "anmald_datum": anmald_datum})

    def delete_ko(self, ko_id):
        return self.api.delete(f"/api/parkering/ko/{ko_id}")

    def erbjud(self, plats_id):
        return self.api.post("/api/parkering/erbjudanden", json={"plats_id": plats_id})

    def accept(self, plats_id):
        return self.api.post(f"/api/parkering/erbjudanden/{plats_id}/accept")

    def neka(self, plats_id):
        return self.api.post(f"/api/parkering/erbjudanden/{plats_id}/tacka-nej")

    def statistik(self, as_of=None):
        params = {"as_of": as_of} if as_of is not None else None
        return self.api.get("/api/parkering/statistik", params=params)


@pytest.fixture
def park(api):
    return Park(api)


@pytest.fixture
def seed_units(api):
    """The 36 seeded units, read back from the live server (spec §Context
    "Seed facts": 36 units, beteckning 1/1–6/6). Used to resolve unit ids BY
    BETECKNING — ids are never hardcoded (spec §Context)."""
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
        "spec §Context pins exactly 36 seeded units (UNCHANGED); got %d"
        % len(units)
    )
    return units


@pytest.fixture
def unit_id(api, seed_units):
    """Resolver: beteckning -> unit id, from the live seeded register.

    spec §Context: "tests resolve ids by beteckning via GET /api/units,
    never by hard-coded id"."""
    by_beteckning = {u["beteckning"]: u["id"] for u in seed_units}

    def _resolve(beteckning: str) -> int:
        assert beteckning in by_beteckning, "seeded unit %r missing" % beteckning
        return by_beteckning[beteckning]

    return _resolve


# --- shared assertion helpers (importable by test modules) ---------------------

def detail_of(resp):
    """The Swedish error string of a {"detail": "..."} body, byte-exact."""
    body = resp.json()
    assert isinstance(body, dict) and "detail" in body, (
        "expected an {\"detail\": ...} error body, got: %s" % resp.text[:400])
    return body["detail"]


def assert_detail(resp, code, expected):
    assert resp.status_code == code, (
        "expected %s, got %s: %s" % (code, resp.status_code, resp.text[:400]))
    assert detail_of(resp) == expected, (
        "error string must be byte-exact: expected %r, got %r"
        % (expected, detail_of(resp)))


def items_of(resp):
    body = resp.json()
    assert isinstance(body, dict) and "items" in body, (
        "expected an {\"items\": [...]} body, got: %s" % resp.text[:400])
    return body["items"]


# --- worked-example chain (spec "Worked example", normative) -------------------
#
# Fresh seed. A = 2/1, B = 2/2, C = 2/3, D = 2/4 (resolved by beteckning).
# Queue-row ids are assigned in join order: B, A, C, (D). Returns the built
# posture; every step is itself asserted by test_worked_example_steps_0_to_6 —
# the shared helper only replays it for legs that need the END posture
# (steps 8/9, statistik, place deletion, persistence).

def build_chain(park, unit_id, upto=7):
    """Replay worked-example steps 0..upto (1-based), returning a dict with the
    ids. Does NOT assert intermediate bodies (the dedicated chain test does)."""
    ids = {"A": unit_id("2/1"), "B": unit_id("2/2"),
           "C": unit_id("2/3"), "D": unit_id("2/4")}
    p1 = park.create_plats("P1", "bil", 25000)
    assert p1.status_code == 201, p1.text
    ids["P1"] = p1.json()["id"]
    p2 = park.create_plats("P2", "bil", 25000)
    assert p2.status_code == 201, p2.text
    ids["P2"] = p2.json()["id"]
    if upto < 1:
        return ids
    j1 = park.join(ids["B"], "bil", "2026-01-05")   # step 1
    assert j1.status_code == 201, j1.text
    ids["ko_B"] = j1.json()["id"]
    j2 = park.join(ids["A"], "bil", "2026-01-10")
    assert j2.status_code == 201, j2.text
    ids["ko_A"] = j2.json()["id"]
    j3 = park.join(ids["C"], "bil", "2026-02-01")
    assert j3.status_code == 201, j3.text
    ids["ko_C"] = j3.json()["id"]
    if upto < 2:
        return ids
    assert park.erbjud(ids["P1"]).status_code == 201      # step 2
    if upto < 3:
        return ids
    assert park.neka(ids["P1"]).status_code == 200        # step 3: B declinerar
    if upto < 4:
        return ids
    assert park.neka(ids["P1"]).status_code == 200        # step 4: A declinerar
    if upto < 5:
        return ids
    assert park.accept(ids["P1"]).status_code == 200      # step 5: C accepterar
    if upto < 6:
        return ids
    # step 6: no `ko` row left (C is kopplad) -> TOM 409, P2 unchanged
    assert park.erbjud(ids["P2"]).status_code == 409
    if upto < 7:
        return ids
    j4 = park.join(ids["D"], "bil", "2026-03-01")         # step 7
    assert j4.status_code == 201, j4.text
    ids["ko_D"] = j4.json()["id"]
    assert park.erbjud(ids["P2"]).status_code == 201      # D erbjuden P2
    return ids


# --- whole-day ISO helper (FR-10 definition, spec-pinned arithmetic) -----------

def vantetid_dagar(anmald_datum: str, as_of: str) -> int:
    d0 = datetime.date.fromisoformat(anmald_datum)
    d1 = datetime.date.fromisoformat(as_of)
    return (d1 - d0).days


# --- SPA reachability crawler (T04 idiom, reused) -------------------------------

SCRIPT_SRC = re.compile(r"""<script[^>]*\bsrc\s*=\s*['"]([^'"]+)['"]""", re.I)
MODULE_REF = re.compile(r"""(?:from\s+|import\s*\(\s*|import\s+)['"]([^'"]+)['"]""")
