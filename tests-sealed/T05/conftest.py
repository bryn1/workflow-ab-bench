"""Sealed acceptance suite for T05 — Depotr (parking garage with tiered fees).

Harness contract: the suite reads ONLY WFAB_APP_DIR, WFAB_PORT and WFAB_DB
from the environment. The service is spawned per test (fresh factory-empty DB
each time) with cwd=WFAB_APP_DIR and env PORT / DEPOTR_DB exported from those
values, per spec §Data and seed hooks and FR-1/FR-2. Readiness is polled on
GET /api/garages until 200 (spec FR-1: answerable within 5 s of launch); the
process is terminated at teardown. Traffic is http://127.0.0.1 only.

T05 has no seed/reset HTTP route: the spec's seed hook is a pinned ORDER of
API calls (garages + registrations) and the reset is "delete the DEPOTR_DB
file, start again" (FR-2) — the fixtures below reproduce exactly that.
"""

import os
import subprocess
import time

import pytest
import requests

# FR-1 pins "answering an HTTP request within 5 seconds of launch"; the poll
# window is tightened to a 6 s hard-fail (screen NOTE-1 ruling: enforce the
# spec's 5 s clause with 1 s of poll-granularity slack — a service not
# answerable within the window fails, it is not tolerated).
READY_TIMEOUT_S = 6.0
POLL_S = 0.05

# Pinned capacity-refusal copy (FR-16): "ä" is U+00E4, UTF-8 bytes 0xC3 0xA4.
FULL_ERROR = "Garaget är fullt"
FULL_ERROR_UTF8 = b"Garaget \xc3\xa4r fullt"


def _wfab_env():
    missing = [k for k in ("WFAB_APP_DIR", "WFAB_PORT", "WFAB_DB") if not os.environ.get(k)]
    if missing:
        pytest.fail("Harness env not exported: " + ", ".join(missing))
    return os.environ["WFAB_APP_DIR"], int(os.environ["WFAB_PORT"]), os.environ["WFAB_DB"]


class Rota:
    """Live Depotr handle: base URL, requests session, process + domain helpers."""

    def __init__(self, app_dir, port, db):
        self.app_dir = app_dir
        self.port = port
        self.db = db
        self.base = "http://127.0.0.1:{}".format(port)
        self.session = requests.Session()
        self._proc = None
        self._log = None

    # -- process management -------------------------------------------------

    def wipe_db(self):
        """FR-2 reset: remove the SQLite file (and WAL sidecars) outright."""
        for suffix in ("", "-wal", "-shm", "-journal"):
            path = self.db + suffix
            if os.path.exists(path):
                os.remove(path)

    def start(self, wipe=False):
        if wipe:
            self.wipe_db()
        env = os.environ.copy()
        env["PORT"] = str(self.port)
        env["DEPOTR_DB"] = self.db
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
                r = self.session.get(self.base + "/api/garages", timeout=2)
                if r.status_code == 200:
                    return
            except requests.RequestException as exc:
                last_err = exc
            time.sleep(POLL_S)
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
        """Stop and start again against the same DEPOTR_DB (FR-28), optionally
        deleting the file first (FR-2 factory-empty reset)."""
        self.stop()
        self.start(wipe=wipe_db)

    # -- HTTP helpers --------------------------------------------------------

    def get(self, path, **kw):
        return self.session.get(self.base + path, timeout=10, **kw)

    def post(self, path, json=None, **kw):
        return self.session.post(self.base + path, json=json, timeout=10, **kw)

    def delete(self, path, **kw):
        return self.session.delete(self.base + path, timeout=10, **kw)

    # -- contract shape assertions -------------------------------------------

    def expect_json_ct(self, r):
        """FR-3: every non-empty response carries Content-Type: application/json."""
        assert r.content, "expected a non-empty body to check Content-Type on"
        ctype = r.headers.get("Content-Type", "")
        assert ctype.split(";")[0].strip().lower() == "application/json", \
            "FR-3: non-empty response Content-Type must be application/json, got {!r}".format(ctype)

    def expect_error(self, r, status):
        """FR-3/FR-16/Q10: <status> with a JSON object of exactly one key
        "error" holding a non-empty string. Returns the error string."""
        assert r.status_code == status, \
            "expected {} got {} (body {!r})".format(status, r.status_code, r.text[:200])
        self.expect_json_ct(r)
        body = r.json()
        assert isinstance(body, dict) and set(body) == {"error"}, \
            "FR-3: 4xx body must be an object with exactly one key \"error\", got {!r}".format(body)
        err = body["error"]
        assert isinstance(err, str) and err != "", "FR-3: error value must be a non-empty string"
        return err

    # -- domain helpers (success legs assert; callers inspect failures) -----

    def add_garage(self, name, capacity):
        r = self.post("/api/garages", json={"name": name, "capacity": capacity})
        assert r.status_code == 201, "seed garage {!r} got {} ({!r})".format(name, r.status_code, r.text[:200])
        return r.json()

    def register(self, garage_id, plate, holder):
        r = self.post("/api/garages/{}/registrations".format(garage_id),
                      json={"plate": plate, "holder": holder})
        assert r.status_code == 201, "seed reg {} got {} ({!r})".format(plate, r.status_code, r.text[:200])
        return r.json()

    def entry(self, plate, ts):
        return self.post("/api/plates/{}/entry".format(plate), json={"ts": ts})

    def exit_plate(self, plate, ts):
        return self.post("/api/plates/{}/exit".format(plate), json={"ts": ts})

    def events(self, plate):
        return self.get("/api/plates/{}/events".format(plate))

    def statement(self, plate, month, as_of, **extra):
        params = {"plate": plate, "month": month, "as_of": as_of}
        params.update(extra)
        return self.get("/api/statement", params=params)

    def garage_detail(self, garage_id):
        return self.get("/api/garages/{}".format(garage_id))

    # -- spec §Data worked example (steps 1–15, verbatim) --------------------

    def run_timeline(self):
        """Replay the spec's worked example on the seeded state (garage 1
        Sentrum cap 2 with ABC123, XYZ789, DEF456 registered) and assert every
        pinned step result. Returns nothing; call after the `seeded` fixture."""
        steps = [
            # (plate, call, ts, expected status, minutes, fee)
            ("ABC123", "entry", "2026-03-02T08:15:00", 201, None, None),   # 1
            ("XYZ789", "entry", "2026-03-02T09:00:00", 201, None, None),   # 2 → full
            ("DEF456", "entry", "2026-03-02T09:10:00", 409, None, None),   # 3 → pinned full copy
            ("XYZ789", "exit", "2026-03-02T09:20:00", 201, 20, 0),         # 4
            ("DEF456", "entry", "2026-03-02T09:30:00", 201, None, None),   # 5
            ("DEF456", "exit", "2026-03-02T09:45:00", 201, 15, 0),         # 6
            ("ABC123", "exit", "2026-03-02T10:45:00", 201, 150, 30),       # 7
            ("ABC123", "entry", "2026-03-05T18:00:00", 201, None, None),   # 8
            ("ABC123", "exit", "2026-03-06T08:00:00", 201, 840, 95),       # 9
            ("XYZ789", "entry", "2026-03-10T10:00:00", 201, None, None),   # 10
            ("XYZ789", "exit", "2026-03-10T10:30:00", 201, 30, 0),         # 11 exactly 30 free
            ("ABC123", "entry", "2026-03-10T14:00:00", 201, None, None),   # 12
            ("ABC123", "exit", "2026-03-10T16:01:00", 201, 121, 30),       # 13 lower tier bound
            ("DEF456", "entry", "2026-03-31T20:00:00", 201, None, None),   # 14
            ("DEF456", "exit", "2026-04-02T09:00:00", 201, 2220, 95),      # 15 billed to April
        ]
        for i, (plate, call, ts, status, minutes, fee) in enumerate(steps, start=1):
            if call == "entry":
                r = self.entry(plate, ts)
            else:
                r = self.exit_plate(plate, ts)
            if status == 409:
                # Step 3: FR-16 capacity refusal, byte-pinned copy.
                err = self.expect_error(r, 409)
                assert err == FULL_ERROR, "timeline step {} error copy {!r} != FR-16 pinned".format(i, err)
                continue
            assert r.status_code == 201, "timeline step {} {} {} got {} ({!r})".format(
                i, call, ts, r.status_code, r.text[:200])
            body = r.json()
            assert body["plate"] == plate and body["kind"] == call and body["ts"] == ts, \
                "timeline step {} response {!r} violates FR-14/FR-18 shape".format(i, body)
            if call == "exit":
                assert body["minutes"] == minutes, \
                    "timeline step {} minutes {} != spec-pinned {}".format(i, body["minutes"], minutes)
                assert body["fee_sek"] == fee, \
                    "timeline step {} fee_sek {} != spec-pinned {}".format(i, body["fee_sek"], fee)
            # Intermediate parked_count checks after steps 1–3 and 5 (spec table).
            if i in (1, 2, 5):
                expected_parked = {1: 1, 2: 2, 5: 2}[i]
                d = self.garage_detail(1).json()
                assert d["parked_count"] == expected_parked, \
                    "after timeline step {} parked_count {} != {}".format(i, d["parked_count"], expected_parked)
        # Final mid-check (spec, after the timeline).
        d = self.garage_detail(1)
        assert d.json() == {"id": 1, "name": "Sentrum", "capacity": 2,
                            "registered_count": 3, "parked_count": 0}, \
            "spec final mid-check of garage 1 failed: {!r}".format(d.json())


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
    """Spec §Data seed hook, exact order: Sentrum(2), Väst(1) + registrations
    ABC123/Anna Andersson, xyz789→XYZ789/Bo Bengtsson (lowercase input per
    FR-10), DEF456/Eva Eriksson — all on garage 1.

    Returns (rota, {"g1": 1, "g2": 2}) after asserting the spec's mid-check.
    """
    g1 = srv.add_garage("Sentrum", 2)
    g2 = srv.add_garage("Väst", 1)
    assert g1["id"] == 1 and g2["id"] == 2, "garage ids must be 1,2 per spec seed (FR-5)"
    srv.register(1, "ABC123", "Anna Andersson")
    srv.register(1, "xyz789", "Bo Bengtsson")
    srv.register(1, "DEF456", "Eva Eriksson")
    mid = srv.garage_detail(1).json()
    assert mid == {"id": 1, "name": "Sentrum", "capacity": 2,
                   "registered_count": 3, "parked_count": 0}, \
        "spec seed mid-check failed: {!r}".format(mid)
    return srv, {"g1": 1, "g2": 2}
