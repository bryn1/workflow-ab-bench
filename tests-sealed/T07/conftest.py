"""Sealed acceptance suite for T07 — Snittberäknaren (weighted grade-point service).

Harness contract: the suite reads ONLY WFAB_APP_DIR, WFAB_PORT and WFAB_DB
from the environment. The server is spawned per test (fresh factory-empty DB
each time) with cwd=WFAB_APP_DIR and PORT / SNITT_DB exported from those
values, per spec §Data and seed hooks. FR-1 pins the start-up time ("answers
HTTP requests sent to 127.0.0.1 at that port within 5 seconds of launch"),
so readiness is polled up to that pin plus a 1s grace (6.0s total) and a
slower start hard-fails; the process is terminated at teardown. Traffic is
http://127.0.0.1 only.

Mean rule for every assertion in this suite: a mean is compared as the EXACT
wire token ("19.00", "1.63", "0.00") or as JSON null — never as a Python
float. Bodies are parsed with parse_float=decimal.Decimal so the printed
digits of every number token survive into the assertions.
"""

import decimal
import json
import os
import re
import subprocess
import time

import pytest
import requests

# F13 FIX-1 (screen F1): FR-1 pins answering within 5 seconds of launch.
# Enforced — a service not answering by pin + 1s grace hard-fails the run.
READY_TIMEOUT_S = 6.0

# Spec §Data seed hooks — pupils and subjects in this exact creation order.
PUPILS = ["Alice", "Bo", "Stina", "David", "Elin"]
AMNEN = [
    ("Matte", 3), ("Svenska", 4), ("Historie", 1), ("Biologi", 2),
    ("Musik", 6), ("Bild", 1), ("Slöjd", 2), ("Idrott", 6),
]
# Spec worked example — (elev_id, amne_id, grade) in creation order → row ids 1..14.
GRADE_ROWS = [
    (1, 1, "A"), (1, 2, "A"), (1, 3, "E"),
    (2, 1, "F"), (2, 2, "C"), (2, 4, "A"),
    (3, 1, "F"), (3, 2, "F"), (3, 3, "F"),
    (4, 3, "E"), (4, 6, "D"), (4, 5, "F"), (4, 8, "F"), (4, 7, "F"),
]


def _wfab_env():
    missing = [k for k in ("WFAB_APP_DIR", "WFAB_PORT", "WFAB_DB") if not os.environ.get(k)]
    if missing:
        pytest.fail("Harness env not exported: " + ", ".join(missing))
    return os.environ["WFAB_APP_DIR"], int(os.environ["WFAB_PORT"]), os.environ["WFAB_DB"]


# -- wire-format helpers ------------------------------------------------------

def json_of(r):
    """Parse a response body keeping every number token's exact printed digits."""
    return json.loads(r.content.decode("utf-8"), parse_float=decimal.Decimal)


def mean_str(entry):
    """Exact mean wire token of a parsed snitt/ranking entry, or None for JSON null."""
    m = entry["mean"]
    if m is None:
        return None
    assert isinstance(m, (decimal.Decimal, int)), \
        "FR-21: mean must be a JSON number token or null, got {!r}".format(m)
    return str(m)


def mean_tokens(r):
    """All raw "mean" value tokens of a body, in order, as printed bytes."""
    return re.findall(r'"mean"\s*:\s*([^,}\s\]]+)', r.content.decode("utf-8"))


def assert_json_ct(r):
    """FR-3: every non-empty response carries Content-Type: application/json."""
    assert r.content, "expected a non-empty body to check Content-Type on"
    ctype = r.headers.get("Content-Type", "")
    assert ctype.startswith("application/json"), \
        "FR-3: non-empty response Content-Type must be application/json, got {!r}".format(ctype)


class Snitt:
    """Live service handle: base URL, requests session, stop/restart helpers."""

    def __init__(self, app_dir, port, db):
        self.app_dir = app_dir
        self.port = port
        self.db = db
        self.base = "http://127.0.0.1:{}".format(port)
        self.session = requests.Session()
        self._proc = None
        self._log = None

    # -- process management ---------------------------------------------------

    def _wipe_db(self):
        for suffix in ("", "-wal", "-shm", "-journal"):
            path = self.db + suffix
            if os.path.exists(path):
                os.remove(path)

    def start(self, wipe=False):
        if wipe:
            self._wipe_db()
        env = os.environ.copy()
        env["PORT"] = str(self.port)
        env["SNITT_DB"] = self.db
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
                r = self.session.get(self.base + "/api/elev", timeout=2)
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
        """Stop, optionally delete the SQLite file, start again (FR-28 / EB-10)."""
        self.stop()
        self.start(wipe=wipe_db)

    # -- HTTP helpers ----------------------------------------------------------

    def get(self, path, **kw):
        return self.session.get(self.base + path, timeout=10, **kw)

    def post(self, path, json=None, **kw):
        return self.session.post(self.base + path, json=json, timeout=10, **kw)

    def put(self, path, json=None, **kw):
        return self.session.put(self.base + path, json=json, timeout=10, **kw)

    def delete(self, path, **kw):
        return self.session.delete(self.base + path, timeout=10, **kw)

    # -- sequence replays (spec §Data; reused by fixtures AND the replay test) --

    def run_seed_sequence(self):
        """Spec seed hook, exact order; asserts pinned ids 1..5 / 1..8 (FR-4, FR-9)."""
        for i, name in enumerate(PUPILS, 1):
            r = self.post("/api/elev", json={"name": name})
            assert r.status_code == 201, "seed pupil {!r} got {}".format(name, r.status_code)
            assert r.json()["id"] == i, "seed pupil {!r} must get id {}".format(name, i)
        for i, (name, hp) in enumerate(AMNEN, 1):
            r = self.post("/api/amne", json={"name": name, "hp": hp})
            assert r.status_code == 201, "seed subject {!r} got {}".format(name, r.status_code)
            assert r.json()["id"] == i, "seed subject {!r} must get id {}".format(name, i)

    def run_worked_sequence(self):
        """Spec worked example, exact order; asserts grade row ids 1..14 (FR-14)."""
        for i, (elev_id, amne_id, grade) in enumerate(GRADE_ROWS, 1):
            r = self.post("/api/betyg", json={"elev_id": elev_id, "amne_id": amne_id, "grade": grade})
            assert r.status_code == 201, "seed grade {} got {}".format((elev_id, amne_id, grade), r.status_code)
            assert r.json()["id"] == i, "seed grade row {} must get id {}".format((elev_id, amne_id, grade), i)

    # -- domain seeders (spec-exact happy paths only; negative legs use raw verbs)

    def add_pupil(self, name):
        r = self.post("/api/elev", json={"name": name})
        assert r.status_code == 201, "seed pupil {!r} got {}".format(name, r.status_code)
        return r.json()

    def add_subject(self, name, hp):
        r = self.post("/api/amne", json={"name": name, "hp": hp})
        assert r.status_code == 201, "seed subject {!r} got {}".format(name, r.status_code)
        return r.json()

    def add_grade(self, elev_id, amne_id, grade):
        r = self.post("/api/betyg", json={"elev_id": elev_id, "amne_id": amne_id, "grade": grade})
        assert r.status_code == 201, "seed grade {} got {}".format((elev_id, amne_id, grade), r.status_code)
        return r.json()


def snapshot(srv):
    """Full observable state, byte-exact: status + raw bytes of every read endpoint (FR-28)."""
    paths = ["/api/elev", "/api/amne", "/api/ranking"]
    for elev_id in range(1, 6):
        paths.append("/api/elev/{}/betyg".format(elev_id))
        paths.append("/api/elev/{}/snitt".format(elev_id))
    return [(p, srv.get(p).status_code, srv.get(p).content) for p in paths]


@pytest.fixture()
def srv():
    """One live service per test on a factory-empty DB (test-order independent)."""
    app_dir, port, db = _wfab_env()
    rota = Snitt(app_dir, port, db)
    rota.start(wipe=True)
    yield rota
    rota.stop()


@pytest.fixture()
def seeded(srv):
    """Spec §Data seed hook: pupils 1..5 and subjects 1..8 in exact creation order."""
    srv.run_seed_sequence()
    return srv


@pytest.fixture()
def worked(seeded):
    """Spec worked example: grade rows 1..14 on top of the spec seed."""
    seeded.run_worked_sequence()
    return seeded
