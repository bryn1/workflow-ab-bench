"""Sealed acceptance suite — harness scaffolding for benchmark task T09
("Möten och protokoll": meeting register + protocol points + one-way decision
markers + the "överblivna" leftover-points query) on the BRF Syrsan admin app.

Harness contract — the boot/door/DB boilerplate below is the T04 conftest idiom
carried over VERBATIM (pinned at the pre-freeze fix pass from the read-only
reference clone at HEAD 9a9402f):

* Configured by EXACTLY three host-provided env vars:
      WFAB_APP_DIR  directory the server is launched from (the repo root, cwd)
      WFAB_PORT     TCP port the server binds (loopback only; else free port)
      WFAB_DB       scratch SQLite file for this run (BOSTADSRATT_DB)
* A single server process is spawned once per session:
      cwd  = WFAB_APP_DIR (repo root); argv = python app/server.py
      env  PORT = WFAB_PORT, BOSTADSRATT_DB = WFAB_DB,
           SYRSAN_DOOR_TOKEN = DOOR_TOKEN (armed door — skips the
           DemoWriteGuard 10-writes/300 s bucket that would false-red the
           many-mutation posture of this suite; spec §C-1)
  Every request carries the door cookie syrsan_door = DOOR_TOKEN (app/door.py).
* Readiness polled <= 30 s; failure is a loud RuntimeError (NEVER a skip).
* Per-test isolation: POST /api/seed/reset before every test (spec §C-1 hook;
  T09's FR-10 widens only WHAT it wipes). A hard 200 is required.
* The restart-persistence leg (FR-10 / acceptance #9) spawns an EXTRA server
  on a free loopback port against the SAME WFAB_DB file via `spawn_server`.
* Only http://127.0.0.1:<port> is ever contacted; requests + pytest only.

Everything a test EXPECTS is derived from the spec/clarifications ONLY: byte-
exact Swedish messages from the endpoint table, and the strict-ISO date
semantics MIRRORED here from the verbatim excerpt in spec §C-3 (never imported
from the app). Members are resolved BY VALUE from the live /api/members against
the ten full names pinned in spec §C-6 — never hardcoded ids.
"""
import datetime as _dt
import os
import re
import socket
import subprocess
import sys
import tempfile
import time

import pytest
import requests

APP_DIR = os.environ.get("WFAB_APP_DIR", "")

# Pinned door posture (T04/T03 idiom; app/door.py at clone HEAD 9a9402f):
# door ARMED -> DemoWriteGuard skipped; every session presents this cookie.
DOOR_TOKEN = "wfab-sealed-suite-door-token"  # ASCII-only: latin-1 header encoding
DOOR_COOKIE = "syrsan_door"


# --- mirrored strict-ISO date check (spec §C-3 verbatim excerpt) -------------

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def is_valid_iso_date(s):
    """Strict ISO YYYY-MM-DD: correct shape AND a real calendar date
    (2024-13-45 -> False). MIRROR of the validator quoted in spec §C-3 —
    the suite's own oracle for datum/forfallen/as_of validation legs."""
    if not s or not _DATE_RE.match(s):
        return False
    try:
        _dt.date.fromisoformat(s)
        return True
    except ValueError:
        return False


# --- host contract: read ONLY the three WFAB_* variables ---------------------

def _require_app_dir() -> str:
    app_dir = os.environ.get("WFAB_APP_DIR")
    if not app_dir:
        raise RuntimeError(
            "WFAB_APP_DIR is not set; this sealed suite must be run by the "
            "benchmark harness which spawns the app server (see docstring)."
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
    fd, path = tempfile.mkstemp(prefix="wfab_t09_", suffix=".db")
    os.close(fd)
    return path


# --- server process helpers (session server + restart-persistence leg) -------

def _spawn_server(app_dir: str, port: int, db_path: str):
    env = dict(os.environ)
    env["PORT"] = str(port)
    env["BOSTADSRATT_DB"] = db_path
    env["SYRSAN_DOOR_TOKEN"] = DOOR_TOKEN
    env.pop("PUBLISH_MODE", None)
    env.pop("BOSTADSRATT_PUBLISH_MODE", None)

    log = tempfile.NamedTemporaryFile(
        mode="w+b", prefix="wfab_t09_server_", suffix=".log", delete=False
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
        except Exception as exc:
            last_err = exc
        time.sleep(0.25)
    raise RuntimeError(
        "server not ready within %ss at %s; last error: %r\nlog tail:\n%s"
        % (timeout, base_url, last_err, _log_tail(log))
    )


class Api:
    """Thin requests wrapper pinned to the loopback base URL. The session
    always carries the armed-door cookie. JSON parsed leniently; a non-JSON
    body comes back as raw .text (content legs assert on JS/HTML strings)."""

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

    def delete(self, path, **kw):
        return self._request("DELETE", path, **kw)

    def get_json(self, path, **kw):
        resp = self.get(path, **kw)
        resp.raise_for_status()
        return resp.json()


def detail(resp):
    """The {"detail": <str>} manual-error idiom pinned by spec §C-2/Q10 for
    every validation named in the endpoint table."""
    try:
        return resp.json().get("detail")
    except Exception:
        return None


# --- session-scoped server lifecycle -------------------------------------------

@pytest.fixture(scope="session")
def wfab_db() -> str:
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


@pytest.fixture
def spawn_server():
    """FR-10 persistence / acceptance #9: extra server process on a free
    loopback port against the SAME WFAB_DB file; terminated at teardown."""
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


# --- per-test isolation via the app's own seed/reset hook --------------------

@pytest.fixture(autouse=True)
def _reset_db(api):
    """Restore the canonical seed before every test (spec §C-1; FR-10 widens
    the wipe to punkter+motes, asserted separately in test_g). A non-200 here
    means the isolation hook is broken: fail loudly, never skip."""
    resp = api.post("/api/seed/reset")
    assert resp.status_code == 200, (
        "seed/reset isolation hook must return 200; got %s: %s"
        % (resp.status_code, resp.text[:400])
    )
    yield


# --- T09 domain helpers (paths verbatim from the spec endpoint table) --------

class Motes:
    """Client for the new /api/motes surface. Paths are exactly those the spec
    pins (FR-2…FR-9). Every method returns the raw requests.Response; no
    status is swallowed here."""

    def __init__(self, api):
        self.api = api

    def create_mote(self, datum, amne, status=None):
        body = {"datum": datum, "amne": amne}
        if status is not None:
            body["status"] = status
        return self.api.post("/api/motes", json=body)

    def list_motes(self):
        return self.api.get("/api/motes")

    def get_mote(self, mote_id):
        return self.api.get(f"/api/motes/{mote_id}")

    def put_mote(self, mote_id, datum, amne, status):
        return self.api.put(f"/api/motes/{mote_id}",
                            json={"datum": datum, "amne": amne, "status": status})

    def delete_mote(self, mote_id):
        return self.api.delete(f"/api/motes/{mote_id}")

    def create_punkt(self, mote_id, rubrik, ansvarig=None, forfallen=None):
        body = {"rubrik": rubrik}
        if ansvarig is not None:
            body["ansvarig"] = ansvarig
        if forfallen is not None:
            body["forfallen"] = forfallen
        return self.api.post(f"/api/motes/{mote_id}/punkter", json=body)

    def list_punkter(self, mote_id):
        return self.api.get(f"/api/motes/{mote_id}/punkter")

    def put_punkt(self, mote_id, punkt_id, rubrik, ansvarig=None, forfallen=None):
        body = {"rubrik": rubrik}
        if ansvarig is not None:
            body["ansvarig"] = ansvarig
        if forfallen is not None:
            body["forfallen"] = forfallen
        return self.api.put(f"/api/motes/{mote_id}/punkter/{punkt_id}", json=body)

    def delete_punkt(self, mote_id, punkt_id):
        return self.api.delete(f"/api/motes/{mote_id}/punkter/{punkt_id}")

    def beslut(self, mote_id, punkt_id, beslut):
        return self.api.post(f"/api/motes/{mote_id}/punkter/{punkt_id}/beslut",
                             json={"beslut": beslut})

    def overblivna(self, as_of=None):
        params = {} if as_of is None else {"as_of": as_of}
        return self.api.get("/api/motes/overblivna", params=params)


@pytest.fixture
def motes(api):
    return Motes(api)


# Spec §C-6 (verbatim): the ten seeded members, ids 1-10 in this order,
# full name = fornamn + single space + efternamn. Used to resolve names BY
# VALUE against the live server — the ids themselves are never hardcoded.
SEED_MEMBER_NAMES = [
    "Anna Lindqvist", "Erik Nilsson", "Maria Johansson", "Karl Eriksson",
    "Sofia Andersson", "Lars Persson", "Ingrid Svensson",
    "Oskar Gustafsson", "Elsa Olsson", "Nils Larsson",
]


@pytest.fixture
def members(api):
    """The ten seeded members, read back from the live server and pinned
    against the spec §C-6 roster (a mutated seed must not stay internally
    consistent inside this sealed oracle). Returns the raw member rows."""
    resp = api.get("/api/members")
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    full = [f"{m['fornamn']} {m['efternamn']}" for m in items]
    assert sorted(full) == sorted(SEED_MEMBER_NAMES), (
        "spec §C-6 pins exactly these ten seeded members on a fresh seed; "
        "got %r" % (full,)
    )
    return items


@pytest.fixture
def seed_units(api):
    """The 36 seeded units (spec §C-6/§Data: UNCHANGED), read back live."""
    resp = api.get("/api/units")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    units = data["items"] if isinstance(data, dict) and "items" in data else data
    assert isinstance(units, list)
    assert len(units) == 36, "spec pins 36 seeded units (UNCHANGED); got %d" % len(units)
    return units
