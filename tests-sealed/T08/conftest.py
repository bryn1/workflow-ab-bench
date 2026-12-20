"""Sealed acceptance suite for T08 — Lagerfifo (FIFO inventory, COGS, CSV goods-in).

Harness contract: the suite reads ONLY WFAB_APP_DIR, WFAB_PORT and WFAB_DB
from the environment. The server is spawned per test (fresh factory-empty DB
each time) with cwd=WFAB_APP_DIR and PORT / LAGERFIFO_DB exported from those
values, per spec §Data and seed hooks. FR-1 pins the start-up time ("the port
answers an HTTP request on the IPv4 loopback address 127.0.0.1 within 5
seconds of launch"), so readiness is polled up to that pin plus a 1s grace
(6.0s total) and a slower start hard-fails; the process is terminated at
teardown. Traffic is http://127.0.0.1 only.

Money rule for every assertion in this suite: money is compared as EXACT
strings ("470.00"), never as floats and never rounded.
"""

import os
import subprocess
import time

import pytest
import requests

# F13 FIX-1 (screen F1): FR-1 pins answering within 5 seconds of launch.
# Enforced — a service not answering by pin + 1s grace hard-fails the run.
READY_TIMEOUT_S = 6.0

# Exact spec §Data seed CSV (worked example import step).
SEED_CSV = (
    "artikel,datum,antal,enhetspris_kr\n"
    "Kardemummabulle,2026-02-01,25,6.00\n"
    "kanelbulle,2026-01-20,10,3.75\n"
    "Kardemummabulle,2026-02-03,25,6.00\n"
    "Stockholmsmuggla,2026-02-05,10,7.00\n"
    "Kardemummabulle,2026-02-99,10,6.00\n"
    "Kardemummabulle,2026-02-10,0,5.00\n"
).encode("utf-8")

CSV_URL = "/api/import/batches.csv"


def _wfab_env():
    missing = [k for k in ("WFAB_APP_DIR", "WFAB_PORT", "WFAB_DB") if not os.environ.get(k)]
    if missing:
        pytest.fail("Harness env not exported: " + ", ".join(missing))
    return os.environ["WFAB_APP_DIR"], int(os.environ["WFAB_PORT"]), os.environ["WFAB_DB"]


class Lager:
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
        for suffix in ("", "-wal", "-shm", "-journal"):
            path = self.db + suffix
            if os.path.exists(path):
                os.remove(path)

    def start(self, wipe=False):
        if wipe:
            self._wipe_db()
        env = os.environ.copy()
        env["PORT"] = str(self.port)
        env["LAGERFIFO_DB"] = self.db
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
                r = self.session.get(self.base + "/api/articles", timeout=2)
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
        """Stop, optionally delete the SQLite file, start again (FR-2/FR-4 legs)."""
        self.stop()
        self.start(wipe=wipe_db)

    # -- HTTP helpers --------------------------------------------------------

    def get(self, path, **kw):
        return self.session.get(self.base + path, timeout=10, **kw)

    def post(self, path, json=None, **kw):
        return self.session.post(self.base + path, json=json, timeout=10, **kw)

    def delete(self, path, **kw):
        return self.session.delete(self.base + path, timeout=10, **kw)

    def post_csv(self, content, part_name="file", headers=None, raw=False):
        """POST the CSV. raw=True sends the bytes without multipart framing."""
        if raw:
            return self.session.post(self.base + CSV_URL, data=content, headers=headers, timeout=10)
        return self.session.post(
            self.base + CSV_URL,
            files={part_name: ("batches.csv", content, "text/csv")},
            headers=headers,
            timeout=10,
        )

    # -- domain seeders (spec-exact happy paths only; negative legs use raw verbs)

    def add_article(self, namn, lowlarm_antal):
        r = self.post("/api/articles", json={"namn": namn, "lowlarm_antal": lowlarm_antal})
        assert r.status_code == 201, "seed article {!r} got {}".format(namn, r.status_code)
        return r.json()

    def add_batch(self, article_id, antal, enhetspris_kr, datum):
        r = self.post(
            "/api/batches",
            json={"article_id": article_id, "antal": antal, "enhetspris_kr": enhetspris_kr, "datum": datum},
        )
        assert r.status_code == 201, "seed batch art={} {} got {}".format(article_id, (antal, enhetspris_kr, datum), r.status_code)
        return r.json()

    def ship(self, article_id, antal):
        r = self.post("/api/shipments", json={"article_id": article_id, "antal": antal})
        assert r.status_code == 201, "seed shipment art={} {} got {}".format(article_id, antal, r.status_code)
        return r.json()

    def import_csv(self, content=SEED_CSV):
        return self.post_csv(content)


@pytest.fixture()
def srv():
    """One live service per test on a factory-empty DB (test-order independent)."""
    app_dir, port, db = _wfab_env()
    store = Lager(app_dir, port, db)
    store.start(wipe=True)
    yield store
    store.stop()


@pytest.fixture()
def seeded(srv):
    """Spec §Data seed hook, exact order: 2 articles, batches 1-3, SEED_CSV import.

    After this fixture: articles 1=Kanelbulle (lowlarm 30), 2=Kardemummabulle
    (lowlarm 10); batches 1-3 as posted; import creates batches 4 (art 2),
    5 (art 1, via "kanelbulle") and 6 (art 2, duplicate-style row, FR-29).
    """
    a1 = srv.add_article("Kanelbulle", 30)
    a2 = srv.add_article("Kardemummabulle", 10)
    assert a1["id"] == 1 and a2["id"] == 2, "article ids must be 1,2 per spec seed"
    b1 = srv.add_batch(1, 100, "3.50", "2026-01-05")
    b2 = srv.add_batch(1, 50, "4.00", "2026-01-05")
    b3 = srv.add_batch(1, 40, "4.25", "2026-01-12")
    assert b1["id"] == 1 and b2["id"] == 2 and b3["id"] == 3, "batch ids must be 1,2,3 per spec seed"
    r = srv.import_csv()
    assert r.status_code == 200, "seed CSV import got {}".format(r.status_code)
    assert r.json()["imported"] == 3, "seed CSV import must create 3 batches: {!r}".format(r.json())
    return srv


@pytest.fixture()
def worked(seeded):
    """Spec worked example S1-S3 executed (status-pinned only; money is pinned
    by the dedicated worked-example legs in test_fifo.py).

    State after S1-S3: art 1 remaining b3 15 @ 4.25 + b5 10 @ 3.75 (total 25);
    art 2 remaining b6 20 @ 6.00; three shipments exist.
    """
    srv = seeded
    srv.ship(1, 130)  # S1
    srv.ship(1, 45)   # S2
    srv.ship(2, 30)   # S3
    return srv


def snapshot(srv):
    """Full observable state, byte-exact: status+content of every read endpoint."""
    paths = [
        "/api/articles",
        "/api/articles/1",
        "/api/articles/2",
        "/api/articles/1/lager",
        "/api/articles/2/lager",
        "/api/shipments",
        "/api/larm",
    ]
    return [(p, srv.get(p).status_code, srv.get(p).content) for p in paths]
