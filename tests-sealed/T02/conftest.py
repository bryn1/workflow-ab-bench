"""Sealed acceptance suite for T02 — Grill schemaläggaren.

Harness contract: the suite reads ONLY WFAB_APP_DIR, WFAB_PORT and WFAB_DB
from the environment. The server is spawned per test (fresh factory-empty DB
each time) with cwd=WFAB_APP_DIR and PORT / CHORE_DB exported from those
values, per spec §Data and seed hooks. Readiness is polled up to 30s; the
process is terminated at teardown. Traffic is http://127.0.0.1 only.
"""

import os
import subprocess
import sys
import time

import pytest
import requests

READY_TIMEOUT_S = 30.0


def _wfab_env():
    missing = [k for k in ("WFAB_APP_DIR", "WFAB_PORT", "WFAB_DB") if not os.environ.get(k)]
    if missing:
        pytest.fail("Harness env not exported: " + ", ".join(missing))
    return os.environ["WFAB_APP_DIR"], int(os.environ["WFAB_PORT"]), os.environ["WFAB_DB"]


class Rota:
    """Live service handle: base URL, requests session, stop/restart helpers."""

    def __init__(self, app_dir, port, db):
        self.app_dir = app_dir
        self.port = port
        self.db = db
        self.base = "http://127.0.0.1:{}".format(port)
        self.session = requests.Session()
        self._proc = None
        self._log = None

    # -- process management -------------------------------------------------

    def _wipe_db(self):
        for suffix in ("", "-wal", "-shm"):
            path = self.db + suffix
            if os.path.exists(path):
                os.remove(path)

    def start(self, wipe=False):
        if wipe:
            self._wipe_db()
        env = os.environ.copy()
        env["PORT"] = str(self.port)
        env["CHORE_DB"] = self.db
        self._log = open(os.devnull, "w+b")
        self._proc = subprocess.Popen(
            ["python3", "app.py"],
            cwd=self.app_dir,
            env=env,
            stdout=self._log,
            stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + READY_TIMEOUT_S
        last_err = None
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                break
            try:
                r = self.session.get(self.base + "/api/members", timeout=2)
                if r.status_code == 200:
                    return
            except requests.RequestException as exc:
                last_err = exc
            time.sleep(0.2)
        rc = self._proc.poll()
        detail = "exit={}".format(rc) if rc is not None else "still running after poll window"
        if last_err is not None:
            detail += "; last error: {!r}".format(last_err)
        self.stop()
        pytest.fail("service not ready on {} within {}s ({})".format(self.base, READY_TIMEOUT_S, detail))

    def stop(self):
        if self._proc is not None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait(timeout=10)
            self._proc = None
        if self._log is not None:
            self._log.close()
            self._log = None

    def restart(self, wipe_db=False):
        """Stop, optionally delete the SQLite file, start again (FR-28)."""
        self.stop()
        self.start(wipe=wipe_db)

    # -- HTTP helpers --------------------------------------------------------

    def get(self, path, **kw):
        return self.session.get(self.base + path, timeout=10, **kw)

    def post(self, path, json=None, **kw):
        return self.session.post(self.base + path, json=json, timeout=10, **kw)

    def post_empty(self, path, **kw):
        return self.session.post(self.base + path, timeout=10, **kw)

    def delete(self, path, **kw):
        return self.session.delete(self.base + path, timeout=10, **kw)

    # -- domain seeders -------------------------------------------------------

    def add_member(self, name):
        r = self.post("/api/members", json={"name": name})
        assert r.status_code == 201, "seed member {!r} got {}".format(name, r.status_code)
        return r.json()

    def add_chore(self, name, weight, days_between):
        r = self.post("/api/chores", json={"name": name, "weight": weight, "days_between": days_between})
        assert r.status_code == 201, "seed chore {!r} got {}".format(name, r.status_code)
        return r.json()

    def assign(self, week):
        r = self.post_empty("/api/assign?week=" + week)
        assert r.status_code == 200, "assign {} got {}".format(week, r.status_code)
        return r.json()

    def mark_done(self, week, chore_id):
        r = self.post_empty("/api/assignments/{}/done/{}".format(week, chore_id))
        assert r.status_code == 200, "done {}/{} got {}".format(week, chore_id, r.status_code)
        return r.json()


@pytest.fixture()
def srv():
    """One live service per test on a factory-empty DB (test-order independent)."""
    app_dir, port, db = _wfab_env()
    rota = Rota(app_dir, port, db)
    rota.start(wipe=True)
    yield rota
    rota.stop()


@pytest.fixture()
def seeded(srv):
    """Spec §Data seed hook, exact order: Alice, Bo + Diskmaskinen/Soptunnan/Dammsuga.

    Yields (rota, ids) with ids = {"members": [...], "chores": [...]} in
    creation order (ids are 1,2,3... per resource per spec).
    """
    m_alice = srv.add_member("Alice")
    m_bo = srv.add_member("Bo")
    c_disk = srv.add_chore("Diskmaskinen", 3, 7)
    c_sop = srv.add_chore("Soptunnan", 5, 14)
    c_damm = srv.add_chore("Dammsuga", 2, 21)
    assert m_alice["id"] == 1 and m_bo["id"] == 2, "member ids must be 1,2 per spec seed"
    ids = {
        "members": [m_alice["id"], m_bo["id"]],
        "chores": [c_disk["id"], c_sop["id"], c_damm["id"]],
    }
    assert ids["chores"] == [1, 2, 3], "chore ids must be 1,2,3 per spec seed"
    return srv, ids
