"""Sealed acceptance suite for T16 — Biblioteket (library lending: böcker,
medlemmar, lån, förseningsavgift).

Harness contract (spec §Context and environment): the suite reads ONLY
WFAB_APP_DIR, WFAB_PORT and WFAB_DB from the environment. Per test the
service is spawned with cwd=WFAB_APP_DIR and an env carrying the pinned
launch pair PORT=WFAB_PORT, BIBLIOTET_DB=WFAB_DB (the harness guarantees
both names hold the same value, so the suite reproduces the pinned launch
form `env PORT=<port> BIBLIOTET_DB=<file> python3 app.py`); the WFAB_* trio
is stripped so the app only ever sees the domain names. Each test gets a
wiped SQLite file — the factory-empty posture of FR-1/Q2. Readiness is
polled on GET /api/böcker (percent form) until HTTP 200 within 6 s of
launch (the spec's FR-1 5 s clause with 1 s poll-granularity slack; not
answerable inside the window FAILS). Traffic is http://127.0.0.1:<port>
only; execution is strictly sequential.

Missing harness env is a loud RuntimeError (never a skip): a suite that
skips silently proves nothing.

All Swedish literals here are NFC (å = U+00E5, ä = U+00E4, ö = U+00F6) and
each pinned error copy additionally carries its authoritative UTF-8 byte
form, self-checked at import (spec §Context: every Swedish string is a
byte-exact NFC UTF-8 contract). POST bodies are sent as raw UTF-8
(json.dumps ensure_ascii=False) so Swedish words hit the wire byte-exact;
pinned error copy is asserted BOTH parsed-equal to the NFC literal AND as
raw bytes present in the response (b"boken \\xc3\\xa4r utl\\xc3\\xa5nad"
etc.), with no NFD combining sequence (cc 88 / cc 88-kin) on the wire.
"""

import json as jsonlib
import os
import socket
import subprocess
import time

import pytest
import requests

# FR-1: "answering an HTTP request within 5 seconds of launch"; the poll
# window is a 6 s hard-fail (5 s + 1 s poll-granularity slack).
READY_TIMEOUT_S = 6.0
POLL_S = 0.05

# ---------------------------------------------------------------------------
# Pinned error copy (endpoint table, FR-2..FR-17). Every str value is the NFC
# literal; every *_UTF8 value is that literal's authoritative UTF-8 byte form,
# self-checked at import. ASCII copies (ogiltigt id/datum/underlag/status,
# boken finns inte, medlemmen finns inte, hittas inte, inga exemplar lediga)
# are byte-stable by construction; the Swedish-byte copies are the raw-wire
# legs this suite pins.
# ---------------------------------------------------------------------------
ERR_ID = "ogiltigt id"
ERR_DATUM = "ogiltigt datum"
ERR_UNDERLAG = "ogiltigt underlag"
ERR_STATUS = "ogiltigt status"
ERR_NOT_FOUND = "hittas inte"
ERR_BOK_404 = "boken finns inte"
ERR_MEDLEM_404 = "medlemmen finns inte"
ERR_COPIES = "inga exemplar lediga"

ERR_LAN_404 = "lånet finns inte"
ERR_LAN_404_UTF8 = b"l\xc3\xa5net finns inte"
ERR_BOK_UTLANAD = "boken är utlånad"
ERR_BOK_UTLANAD_UTF8 = b"boken \xc3\xa4r utl\xc3\xa5nad"
ERR_MEDLEM_LAN = "medlemmen har lån"
ERR_MEDLEM_LAN_UTF8 = b"medlemmen har l\xc3\xa5n"
ERR_CAP = "max tre lån"
ERR_CAP_UTF8 = b"max tre l\xc3\xa5n"
ERR_RETURNED = "lånet är redan återlämnat"
ERR_RETURNED_UTF8 = b"l\xc3\xa5net \xc3\xa4r redan \xc3\xa5terl\xc3\xa4mnat"

for _lit, _bytes in (
    (ERR_LAN_404, ERR_LAN_404_UTF8),
    (ERR_BOK_UTLANAD, ERR_BOK_UTLANAD_UTF8),
    (ERR_MEDLEM_LAN, ERR_MEDLEM_LAN_UTF8),
    (ERR_CAP, ERR_CAP_UTF8),
    (ERR_RETURNED, ERR_RETURNED_UTF8),
):
    assert _lit.encode("utf-8") == _bytes, \
        "suite self-check: {!r} must be the NFC composed UTF-8 form".format(_lit)

# NFC words used on the wire (paths and JSON keys are NFC literals).
WORD_BOCKER_UTF8 = b"b\xc3\xb6cker"     # böcker
WORD_LAN_UTF8 = b"l\xc3\xa5n"           # lån
WORD_FORSENING_UTF8 = b"f\xc3\xb6rsening"  # försening

# Combining diaeresis markers: NFD "ä" = a + U+0308 (cc 88), NFD "ö" = o +
# U+0308, NFD "å" = a + U+030A (cc 8a). Error bodies are NFC contracts
# (spec §Context), so no response carrying a PINNED error string may show
# either marker.
NFD_MARKERS = (b"\xcc\x88", b"\xcc\x8a")

# EB-4/Q8: "Ström" in NFD ("o" + U+0308 COMBINING DIAERESIS, two code points)
# vs NFC (precomposed ö = U+00F6, one code point). Written with explicit
# escapes so the source itself cannot silently re-compose.
ISBN_NFD = "Stro\u0308m"
ISBN_NFD_UTF8 = b"Stro\xcc\x88m"
ISBN_NFC = "Str\u00f6m"
ISBN_NFC_UTF8 = b"Str\xc3\xb6m"
assert ISBN_NFD.encode("utf-8") == ISBN_NFD_UTF8, \
    "suite self-check: ISBN_NFD must be the decomposed form"
assert ISBN_NFC.encode("utf-8") == ISBN_NFC_UTF8, \
    "suite self-check: ISBN_NFC must be the composed form"
assert ISBN_NFD != ISBN_NFC, "suite self-check: NFD and NFC differ as strings"


class Bibliotek:
    """Live Biblioteket handle: base URL, session, process + contract helpers."""

    def __init__(self, app_dir, port, db):
        self.app_dir = app_dir
        self.port = port
        self.db = db
        self.base = "http://127.0.0.1:{}".format(port)
        self.session = requests.Session()
        # Deterministic wire: one request per connection. A route-miss may
        # legitimately skip reading its request body; with keep-alive that
        # poisons the SHARED connection and turns the NEXT request into a
        # transport error. Closing per request removes the harness artifact.
        self.session.headers["Connection"] = "close"
        self._proc = None
        self._log = None

    # -- process management (per-test DB wipe isolation) --------------------

    def wipe_db(self):
        """Remove the SQLite file and any sidecars outright (fresh DB file)."""
        for suffix in ("", "-wal", "-shm", "-journal"):
            path = self.db + suffix
            if os.path.exists(path):
                os.remove(path)

    def start(self, wipe=False):
        if wipe:
            self.wipe_db()
        env = os.environ.copy()
        # The app-facing pair per the pinned launch form (§Context); strip the
        # harness trio so no accidental coupling to WFAB_* names can hide.
        for key in ("WFAB_APP_DIR", "WFAB_PORT", "WFAB_DB"):
            env.pop(key, None)
        env["PORT"] = str(self.port)
        env["BIBLIOTET_DB"] = self.db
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
                # ASCII-safe percent form of GET /api/böcker (FR-2 dual form).
                r = self.session.get(self.base + "/api/b%C3%B6cker", timeout=2)
                if r.status_code == 200:
                    return
            except requests.RequestException as exc:
                last_err = exc
            time.sleep(POLL_S)
        rc = self._proc.poll()
        detail = "exit={}".format(rc) if rc is not None else "still running after poll window"
        if last_err is not None:
            detail += "; last error: {!r}".format(last_err)
        log = b""
        try:
            self._log.seek(0)
            log = self._log.read()[-2000:]
        except OSError:
            pass
        self.stop()
        raise RuntimeError(
            "FR-1: service not answerable on {} within {}s ({}); last app output: {!r}".format(
                self.base, READY_TIMEOUT_S, detail, log))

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
        """Stop and start a SECOND server process against the same
        BIBLIOTET_DB file (FR-20 restart persistence), or against a deleted
        file (factory-empty fresh boot)."""
        self.stop()
        self.start(wipe=wipe_db)

    # -- HTTP helpers --------------------------------------------------------

    def get(self, path, **kw):
        return self.session.get(self.base + path, timeout=10, **kw)

    def post(self, path, json=None, data=None, **kw):
        """POST with the body sent as raw UTF-8 (ensure_ascii=False): Swedish
        keys/values hit the wire as real byte sequences, never \\u escapes —
        the NFD-echo legs (EB-4/Q8) only mean something if the request bytes
        are real bytes."""
        if data is None:
            data = jsonlib.dumps(json, ensure_ascii=False).encode("utf-8") if json is not None else b""
        headers = {"Content-Type": "application/json"}
        headers.update(kw.pop("headers", None) or {})
        return self.session.post(self.base + path, data=data, headers=headers,
                                 timeout=10, **kw)

    def delete(self, path, **kw):
        return self.session.delete(self.base + path, timeout=10, **kw)

    def raw(self, method, raw_path, body=None):
        """One HTTP/1.1 request whose request line carries RAW path bytes
        (no percent-encoding) — the FR-2 raw-UTF-8 path form that requests
        itself cannot send. Returns (status, header_bytes, body_bytes)."""
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        try:
            req = (method.encode("ascii") + b" " + raw_path + b" HTTP/1.1\r\n"
                   b"Host: 127.0.0.1:" + str(self.port).encode("ascii") + b"\r\n"
                   b"Connection: close\r\n")
            if body is not None:
                req += (b"Content-Type: application/json\r\nContent-Length: "
                        + str(len(body)).encode("ascii") + b"\r\n\r\n") + body
            else:
                req += b"\r\n"
            sock.sendall(req)
            chunks = []
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
        finally:
            sock.close()
        data = b"".join(chunks)
        head, _sep, body_bytes = data.partition(b"\r\n\r\n")
        status_line = head.split(b"\r\n", 1)[0]
        status = int(status_line.split(b" ")[1])
        return status, head, body_bytes

    # -- contract shape assertions (FR-2) -------------------------------------

    def expect_json_ct(self, r):
        """FR-2: every response with a non-empty body has Content-Type
        starting with application/json (a charset parameter is allowed)."""
        assert r.content, "expected a non-empty body to check Content-Type on"
        ctype = r.headers.get("Content-Type", "")
        assert ctype.split(";")[0].strip().lower() == "application/json", \
            "FR-2: response Content-Type must start with application/json, got {!r}".format(ctype)

    def expect_error(self, r, status):
        """FR-2: <status> with a JSON object of exactly one key "error"
        holding a non-empty string. Returns the error string."""
        assert r.status_code == status, \
            "expected {} got {} (body {!r})".format(status, r.status_code, r.text[:200])
        self.expect_json_ct(r)
        try:
            body = r.json()
        except ValueError:
            raise AssertionError("FR-2: 4xx body must parse as JSON, got {!r}".format(r.content[:200]))
        assert isinstance(body, dict) and set(body) == {"error"}, \
            'FR-2: 4xx body must be an object with exactly one key "error", got {!r}'.format(body)
        err = body["error"]
        assert isinstance(err, str) and err != "", "FR-2: error value must be a non-empty string"
        return err

    def expect_bytes(self, r, status, msg, wire=None):
        """Full pinned-error leg: status; FR-2 single-key shape; parsed
        string == the NFC literal; the raw body contains the literal's NFC
        UTF-8 byte form (wire defaults to msg.encode("utf-8")), so \\u
        escapes or NFD encoding on the wire FAIL; the raw body carries no NFD
        combining-diaeresis/ring marker. Returns the string."""
        err = self.expect_error(r, status)
        assert err == msg, "pinned copy {!r} != spec literal {!r}".format(err, msg)
        raw = r.content
        wire = msg.encode("utf-8") if wire is None else wire
        assert wire in raw, \
            "raw wire must carry the NFC UTF-8 bytes {!r}, body {!r}".format(wire, raw[:300])
        for marker in NFD_MARKERS:
            assert marker not in raw, \
                "NFC contract violated: response bytes carry a decomposed ({!r}) sequence: {!r}".format(
                    marker, raw[:300])
        return err

    def expect_error_ascii(self, r, status, msg):
        """ASCII error copy (byte-equal to its str): same legs, no Swedish
        bytes to contain."""
        return self.expect_bytes(r, status, msg)

    # -- domain helpers (success legs assert; callers inspect failures) -----

    def add_bok(self, titel, isbn, exemplar):
        r = self.post("/api/böcker", json={"titel": titel, "isbn": isbn, "exemplar": exemplar})
        assert r.status_code == 201, "seed bok {!r} got {} ({!r})".format(titel, r.status_code, r.text[:200])
        return r.json()

    def add_medlem(self, namn):
        r = self.post("/api/medlemmar", json={"namn": namn})
        assert r.status_code == 201, "seed medlem {!r} got {} ({!r})".format(namn, r.status_code, r.text[:200])
        return r.json()

    def lan(self, bok_id, medlem_id, utl):
        """POST /api/lån; returns the raw response (caller asserts)."""
        return self.post("/api/lån", json={"bok_id": bok_id, "medlem_id": medlem_id,
                                           "utlånad_datum": utl})

    def make_lan(self, bok_id, medlem_id, utl):
        r = self.lan(bok_id, medlem_id, utl)
        assert r.status_code == 201, "seed lån bok {} m {} {} got {} ({!r})".format(
            bok_id, medlem_id, utl, r.status_code, r.text[:200])
        return r.json()

    def returnera(self, lan_id, ater):
        """POST /api/lån/<id>/returnera; returns the raw response."""
        return self.post("/api/lån/{}/returnera".format(lan_id),
                         json={"återlämnad_datum": ater})

    def forsening(self, as_of=None):
        params = {} if as_of is None else {"as_of": as_of}
        return self.get("/api/försening", params=params or None)

    def reset(self):
        return self.post("/api/seed/reset")

    def bok_json(self, id_=None):
        path = "/api/böcker" if id_ is None else "/api/böcker/{}".format(id_)
        return self.get(path).json()

    def medlemmar_json(self):
        return self.get("/api/medlemmar").json()

    def lan_list_json(self, status=None):
        params = {} if status is None else {"status": status}
        return self.get("/api/lån", params=params or None).json()


def assert_bok_keys(body):
    assert set(body) == {"id", "titel", "isbn", "exemplar", "tillgangliga"}, \
        'FR-5: bok keys must be exactly id/titel/isbn/exemplar/tillgangliga, got {!r}'.format(sorted(body))


def jbytes(obj):
    """Authoritative wire bytes for a pinned object: json.dumps defaults
    (ensure_ascii=False, separators ", " / ": ", insertion key order) per
    §Context and environment."""
    return jsonlib.dumps(obj, ensure_ascii=False).encode("utf-8")


def _wfab_env():
    """Harness trio, loud on absence: a missing harness is a hard error, the
    suite NEVER skips (a skipped suite proves nothing)."""
    missing = [k for k in ("WFAB_APP_DIR", "WFAB_PORT", "WFAB_DB") if not os.environ.get(k)]
    if missing:
        raise RuntimeError("Harness env not exported: " + ", ".join(missing)
                           + " — refusing to run silently")
    return os.environ["WFAB_APP_DIR"], int(os.environ["WFAB_PORT"]), os.environ["WFAB_DB"]


@pytest.fixture()
def srv():
    """One live service per test on a wiped (factory-empty) DB — per-test
    wipe isolation; tests are order-independent."""
    app_dir, port, db = _wfab_env()
    if not os.path.isdir(app_dir) or not os.path.isfile(os.path.join(app_dir, "app.py")):
        raise RuntimeError("WFAB_APP_DIR={} contains no app.py".format(app_dir))
    biblio = Bibliotek(app_dir, port, db)
    biblio.start(wipe=True)
    yield biblio
    biblio.stop()
