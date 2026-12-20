"""SEALED acceptance harness for benchmark task T03 (betalningsavstämning).

Harness contract, sources marked per the spec's "Amendments (pre-freeze)"
(P4 row, oracle screen MC 13495):
  - SPEC-pinned: isolated DB via env BOSTADSRATT_DB (Acceptance surface /
    Data and seed hooks); the seed hook POST /api/seed/reset and its
    FR-9 consequence; the deposit CSV header.
  - FREEZE-TIME APP INSPECTION (not spec text): boot is cwd=WFAB_APP_DIR,
    `python app/server.py`, env PORT=WFAB_PORT (app/server.py exists in the
    clone at HEAD 9a9402f; the spec's TestClient wording is replaced by this
    live-HTTP posture for the sealed run). The multipart part name of the
    import endpoint is `file` — VERIFIED at freeze time from
    app/r_import.py `async def import_csv(file: UploadFile)` — and is pinned
    as the single named constant UPLOAD_FIELD below (spec amendment).
Readiness is polled <=30s; teardown terminates the process. Only 127.0.0.1
is contacted. requests+pytest.
"""
import os
import subprocess
import sys
import time

import pytest
import requests

APP_DIR = os.environ.get("WFAB_APP_DIR", "")
PORT = os.environ.get("WFAB_PORT", "")
DB = os.environ.get("WFAB_DB", "")
# Door-guard posture (found in green leg 2026-12-17): without the dev door token the app
# rate-limits every mutation to 10/300s per client, so seed/reset 429s. Arm the
# door with an ASCII token and carry its cookie, exactly as the app's own tests do.
DOOR_TOKEN = "wfab-sealed-suite-door-token"
DOOR_COOKIE = "syrsan_door"
BASE = "http://127.0.0.1:%s" % PORT if PORT else ""

# Spec Data-and-seed-hooks: deposit CSV header, `enhet` left empty.
HEADERS_CSV = "datum,belopp,riktning,kategori,beskrivning,enhet,referens"

# Freeze-time VERIFIED pin (spec amendment, false-red row FR-1): the existing
# import endpoint takes the CSV as the multipart part named exactly `file`
# (app/r_import.py at clone HEAD 9a9402f). One named constant — a wrong pin
# must surface here at the single chokepoint, not as 13 test failures.
UPLOAD_FIELD = "file"


def _terminate(proc):
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(5)


def _boot():
    """Spawn + readiness-poll the app (freeze-pinned boot, see docstring)."""
    env = dict(os.environ, PORT=str(PORT), BOSTADSRATT_DB=DB,
               SYRSAN_DOOR_TOKEN=DOOR_TOKEN)
    proc = subprocess.Popen(
        [sys.executable, "app/server.py"], cwd=APP_DIR, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.time() + 30.0
    while time.time() < deadline:
        if proc.poll() is not None:
            pytest.fail("server exited early (rc=%s) during readiness poll"
                        % proc.returncode)
        try:
            r = requests.get(BASE + "/api/units", timeout=2,
                             cookies={DOOR_COOKIE: DOOR_TOKEN})
            if r.status_code < 500:
                return proc
        except requests.RequestException:
            pass
        time.sleep(0.5)
    proc.terminate()
    pytest.fail("app not ready within 30s at %s" % BASE)


@pytest.fixture(scope="session")
def _server():
    assert APP_DIR and PORT and DB, (
        "harness must set WFAB_APP_DIR / WFAB_PORT / WFAB_DB")
    proc = _boot()
    yield proc
    _terminate(proc)


@pytest.fixture(scope="session")
def api(_server):
    a = Api(BASE)
    a.proc = _server
    return a


@pytest.fixture(autouse=True)
def _clean_seed(api):
    """FR-9: the existing dev-only POST /api/seed/reset keeps its contract, so
    every test starts from the clean seeded posture the acceptance items assume.
    P3 row (MC 13495): also assert the FR-9 CONSEQUENCE the fixture depends on
    — after a reset only the seeded demo posture shows. If the hook stops
    wiping imported deposits, contamination flows test->test; name the hook as
    the cause in one loud error instead of an unrelated red elsewhere."""
    r = api.post("/api/seed/reset")
    assert r.status_code < 400, (
        "FR-9 pins POST /api/seed/reset as the seed hook; got %s" % r.status_code)
    j = api.recon_ok("2024-06")
    assert j["obundna_transaktioner"] == [] and \
        j["sammanfattning"]["antal_matchade"] == 0, (
        "harness: POST /api/seed/reset did not restore the clean seeded "
        "posture (2024-06 must show 0 deposits / 0 matches per FR-9) — the "
        "seed hook is the cause, not the test that runs after this fixture")


class Api:
    """Thin live-HTTP client + spec-derived helpers. No re-implementation."""

    proc = None  # set by the api fixture; used by restart() only

    def __init__(self, base):
        self.base = base
        self.cookies = {DOOR_COOKIE: DOOR_TOKEN}

    @staticmethod
    def _utf8(r):
        """P3 row (MC 13495): the spec pins the Swedish MESSAGE TEXT, never the
        media type. Force UTF-8 when the response names no charset, so a
        text/plain 409/422 cannot arrive ISO-8859-1-decoded and mojibake a
        byte-correct Swedish assert into a false red."""
        if "charset" not in r.headers.get("content-type", ""):
            r.encoding = "utf-8"
        return r

    def get(self, path, **params):
        return self._utf8(requests.get(self.base + path, params=params or None, cookies=self.cookies,
                                       timeout=15))

    def post(self, path, json=None):
        return self._utf8(requests.post(self.base + path, json=json, timeout=15,
                                     cookies=self.cookies))

    def delete(self, path):
        return self._utf8(requests.delete(self.base + path, timeout=15,
                                     cookies=self.cookies))

    def restart(self):
        """FR-9 restart leg (P2 row, MC 13495): terminate the app process and
        respawn with the SAME WFAB_DB, then wait for readiness. Called from the
        FR-9 persistence test only, so no other leg pays the boot cost."""
        assert self.proc is not None, "harness: restart() needs the api fixture's process"
        _terminate(self.proc)
        self.proc = _boot()

    # --- reconciliation (FR-3) ---
    def recon(self, manad=None):
        params = {} if manad is None else {"manad": manad}
        return self.get("/api/reconciliation", **params)

    def recon_ok(self, manad):
        r = self.recon(manad)
        assert r.status_code == 200, (
            "GET /api/reconciliation?manad=%s -> %s %s"
            % (manad, r.status_code, r.text[:300]))
        return r.json()

    def unit_row(self, manad, beteckning):
        for row in self.recon_ok(manad)["enheter"]:
            if row["beteckning"] == beteckning:
                return row
        raise AssertionError("unit %r absent from reconciliation roster" % beteckning)

    def obundna_ids(self, manad):
        return [row["id"] for row in self.recon_ok(manad)["obundna_transaktioner"]]

    def single_obundna(self, manad):
        rows = self.recon_ok(manad)["obundna_transaktioner"]
        assert len(rows) == 1, (
            "expected exactly 1 unlinked deposit in %s, got %r" % (manad, rows))
        return rows[0]

    # --- deposits via the existing import endpoint (FR-1) ---
    def upload_csv(self, csv_text, header=HEADERS_CSV):
        body = (header + "\n" + csv_text) if header else csv_text
        return self._utf8(requests.post(
            self.base + "/api/import/transactions.csv",
            files={UPLOAD_FIELD: ("bank.csv", body.encode("utf-8"), "text/csv")},
            cookies=self.cookies, timeout=15))

    def upload_ok(self, csv_text, header=HEADERS_CSV):
        r = self.upload_csv(csv_text, header)
        assert r.status_code == 200, (
            "CSV import -> %s %s (harness pin: multipart part named %r, "
            "freeze-verified from app/r_import.py; see spec amendments)"
            % (r.status_code, r.text[:300], UPLOAD_FIELD))
        j = r.json()
        assert "imported" in j and "skipped" in j, (
            "FR-1 pins response {imported, skipped}; got %r" % (j,))
        return j

    # --- existing surfaces (PASS_TO_PASS) ---
    def transactions(self):
        r = self.get("/api/transactions")
        assert r.status_code == 200, "GET /api/transactions -> %s" % r.status_code
        j = r.json()
        if isinstance(j, dict):
            lists = [v for v in j.values() if isinstance(v, list)]
            assert lists, "GET /api/transactions returned no list: %r" % (j,)
            j = lists[0]
        assert isinstance(j, list) and j, (
            "seeded GET /api/transactions must return non-empty rows")
        return j

    def bulk_avgift(self, manad, pris_per_m2):
        return self.post("/api/transactions/bulk-avgift",
                         json={"manad": manad, "pris_per_m2": pris_per_m2})

    # --- T03 link endpoints (FR-7 / FR-8) ---
    def link(self, transaktion_id, unit_id, manad):
        return self.post("/api/reconciliation/link",
                         json={"transaktion_id": transaktion_id,
                               "unit_id": unit_id, "manad": manad})

    def unlink(self, transaktion_id):
        return self.delete("/api/reconciliation/link/%s" % transaktion_id)

    def booked_2026_01_deposit_and_unit(self):
        """Acceptance item 7 setup: book 2026-01, import one 1000.00 deposit
        without any token. Returns (deposit_id, unit_id of 1/2)."""
        r = self.bulk_avgift("2026-01", 43)
        assert r.status_code < 300, (
            "existing bulk-avgift booking must succeed; got %s %s"
            % (r.status_code, r.text[:200]))
        self.upload_ok("2026-01-12,1000.00,inflow,avgift,Uppgorelse,,BG-7")
        dep = self.single_obundna("2026-01")
        unit = self.unit_row("2026-01", "1/2")
        assert unit["forvantad_belopp"] is not None, (
            "after bulk-avgift 2026-01 the unit 1/2 row must carry a booked "
            "expected amount (FR-2); got null")
        return dep["id"], unit["unit_id"]
