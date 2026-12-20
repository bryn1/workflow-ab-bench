"""Sealed acceptance suite for T06 — Öppettider (opening-hours API).

Harness contract: the suite reads ONLY WFAB_APP_DIR, WFAB_PORT and WFAB_DB from
the environment. The server is spawned per test (fresh factory-empty DB each
time) with cwd=WFAB_APP_DIR and the env dict carrying exactly the keys pinned
by spec FR-1: "PORT" and "ÖPPETRIDR_DB" (precomposed Ö = U+00D6, UTF-8 C3 96).

The pinned shell form is `env PORT=<port> 'ÖPPETRIDR_DB=<db>' python3 app.py`;
the harness spawns via subprocess.Popen(["python3", "app.py"], env={...}) which
is execve-equivalent — the spec-sanctioned env dict form. VERIFIED 2026-12-18
on this platform (Python 3.10.12, Linux): execve accepts the non-ASCII env key;
the child sees ÖPPETRIDR_DB byte-identically. Readiness is polled up to 30 s;
the process is terminated at teardown. Traffic is http://127.0.0.1 only.
"""

import os
import subprocess
import time

import pytest
import requests

READY_TIMEOUT_S = 30.0

# -- Byte-exact error strings (spec acceptance table, UTF-8 NFC; FR citations) --

ERR_NAMN = "namn måste vara en icke-tom sträng"                                   # FR-6
ERR_DUP = "en butik med det namnet finns redan"                                   # FR-5
ERR_BUTIK = "butik finns inte"                                                    # FR-4
ERR_VD = ("okänd veckodag: använd måndag, tisdag, onsdag, torsdag, fredag, "
          "lördag eller söndag")                                                  # FR-10
ERR_TID = "tid måste vara HH:MM (00:00–23:59) eller 24:00 som intervallets slut"  # FR-11
ERR_ORDER = "från måste ligga före till; intervallet får inte korsa midnatt"      # FR-11
ERR_HALVA = "öppet-undantag måste ha både från och till, eller inget av dem"      # FR-14
ERR_STANGD_TIDER = "stängd-undantag gäller hela dagen och tar inte emot några tider"  # FR-14
ERR_DATUM = "datum måste vara en verklig kalenderdag i formen YYYY-MM-DD"         # FR-15
ERR_TYP = "typ måste vara antingen stängd eller öppen"                             # FR-15
ERR_DUPT = "det finns redan ett undantag för det datumet"                          # FR-16
ERR_UID = "undantag finns inte"                                                   # FR-17
ERR_AS_OF = "as_of måste ha formen YYYY-MM-DDTHH:MM med en verklig dag"           # FR-22
ERR_VECKA = "vecka måste ha formen YYYY-Www och vara en verklig ISO-vecka"        # FR-23
ERR_HITTAS = "hittas inte"                                                        # FR-25

VECKODAGAR = ["måndag", "tisdag", "onsdag", "torsdag", "fredag", "lördag", "söndag"]

# The acceptance-table preamble pins these error strings as a CLOSED set for 4xx
# bodies (screen NOTE-5, frozen reading); malformed-body legs (FIX-2, FR-26
# category (2)) assert membership in this set where the spec does not pin which
# one member an implementation must answer.
CLOSED_4XX = frozenset({
    ERR_NAMN, ERR_DUP, ERR_BUTIK, ERR_VD, ERR_TID, ERR_ORDER, ERR_HALVA,
    ERR_STANGD_TIDER, ERR_DATUM, ERR_TYP, ERR_DUPT, ERR_UID, ERR_AS_OF,
    ERR_VECKA, ERR_HITTAS,
})


def _wfab_env():
    missing = [k for k in ("WFAB_APP_DIR", "WFAB_PORT", "WFAB_DB") if not os.environ.get(k)]
    if missing:
        pytest.fail("Harness env not exported: " + ", ".join(missing))
    return os.environ["WFAB_APP_DIR"], int(os.environ["WFAB_PORT"]), os.environ["WFAB_DB"]


def assert_err(resp, code, msg, why):
    """Assert status + byte-exact {"error": msg} body + FR-2 content type."""
    assert resp.status_code == code, "{}: expected {} got {} ({!r})".format(why, code, resp.status_code, resp.text[:200])
    body = resp.json()
    assert body == {"error": msg}, "{}: error body {!r} != {!r}".format(why, body, {"error": msg})
    assert body["error"] == msg, "{}: error string not byte-exact: {!r}".format(why, body["error"])
    assert resp.headers["Content-Type"].startswith("application/json"), \
        "{}: Content-Type {!r} (FR-2)".format(why, resp.headers.get("Content-Type"))


class OpenHours:
    """Live service handle: base URL, session, boot/stop/restart, seed helpers."""

    def __init__(self, app_dir, port, db):
        self.app_dir = app_dir
        self.port = port
        self.db = db
        self.base = "http://127.0.0.1:{}".format(port)
        self.session = requests.Session()
        self._proc = None
        self._log = None

    # -- process management ----------------------------------------------------

    def _wipe_db(self):
        for suffix in ("", "-wal", "-shm"):
            path = self.db + suffix
            if os.path.exists(path):
                os.remove(path)

    def start(self, wipe=False):
        """Boot per FR-1: cwd=app root, env dict with pinned keys PORT/ÖPPETRIDR_DB."""
        if wipe:
            self._wipe_db()
        env = os.environ.copy()
        env["PORT"] = str(self.port)
        env["ÖPPETRIDR_DB"] = self.db          # precomposed Ö U+00D6; execve-proven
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
                r = self.session.get(self.base + "/api/butiker", timeout=2)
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

    # -- HTTP helpers -----------------------------------------------------------

    def get(self, path, **kw):
        return self.session.get(self.base + path, timeout=10, **kw)

    def post(self, path, json=None, **kw):
        return self.session.post(self.base + path, json=json, timeout=10, **kw)

    def put(self, path, json=None, **kw):
        return self.session.put(self.base + path, json=json, timeout=10, **kw)

    def delete(self, path, **kw):
        return self.session.delete(self.base + path, timeout=10, **kw)

    # -- domain seeders -----------------------------------------------------------

    def add_store(self, namn):
        r = self.post("/api/butiker", json={"namn": namn})
        assert r.status_code == 201, "seed store {!r} got {} {}".format(namn, r.status_code, r.text[:200])
        return r.json()

    def put_weekday(self, sid, veckodag, intervall):
        r = self.put("/api/butiker/{}/oppettider/{}".format(sid, veckodag), json={"intervall": intervall})
        assert r.status_code == 200, "seed PUT {} got {} {}".format(veckodag, r.status_code, r.text[:200])
        return r.json()

    def add_undantag(self, sid, body):
        r = self.post("/api/butiker/{}/undantag".format(sid), json=body)
        assert r.status_code == 201, "seed undantag {} got {} {}".format(body, r.status_code, r.text[:200])
        return r.json()

    # -- full spec seed -------------------------------------------------------------

    def seed_spec(self):
        """Spec §Data and seed hooks, exact order: store 1 + 7 weekday PUTs +
        exceptions 1–5. Returns (store_id, [exception ids in creation order])."""
        store = self.add_store("Kolonialen")
        assert store == {"id": 1, "namn": "Kolonialen"}, "seed store must be id 1 per spec: {!r}".format(store)
        sid = store["id"]
        self.put_weekday(sid, "måndag", [{"fran": "07:00", "till": "12:00"}, {"fran": "11:30", "till": "18:00"}])
        for vd in ("tisdag", "onsdag", "torsdag", "fredag"):
            self.put_weekday(sid, vd, [{"fran": "09:00", "till": "17:00"}])
        self.put_weekday(sid, "lördag", [{"fran": "10:00", "till": "14:00"}])
        self.put_weekday(sid, "söndag", [])
        ids = []
        for body in ({"datum": "2026-01-06", "typ": "stängd"},
                     {"datum": "2026-01-09", "typ": "öppen", "fran": "17:00", "till": "21:00"},
                     {"datum": "2026-01-11", "typ": "öppen", "fran": "08:00", "till": "13:00"},
                     {"datum": "2025-12-31", "typ": "stängd"},
                     {"datum": "2026-01-03", "typ": "öppen"}):
            got = self.add_undantag(sid, body)
            ids.append(got["id"])
        assert ids == [1, 2, 3, 4, 5], "seed exception ids must be 1..5 in order: {!r}".format(ids)
        return sid, ids


@pytest.fixture()
def srv():
    """One live service per test on a factory-empty DB (test-order independent)."""
    app_dir, port, db = _wfab_env()
    rota = OpenHours(app_dir, port, db)
    rota.start(wipe=True)
    yield rota
    rota.stop()


@pytest.fixture()
def seeded(srv):
    """Spec §Data seed hook applied verbatim; yields (service, store_id, exception_ids)."""
    sid, ex_ids = srv.seed_spec()
    return srv, sid, ex_ids
