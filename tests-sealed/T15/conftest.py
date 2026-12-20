"""Sealed acceptance suite for T15 — Kassan (retail day-register: receipts,
refunds, dagsslut reconciliation, cash drawer).

Harness contract (spec §Context): the suite reads ONLY WFAB_APP_DIR, WFAB_PORT
and WFAB_DB from the environment. Per test the service is spawned with
cwd=WFAB_APP_DIR and an env carrying ONLY the app-facing pair
PORT=WFAB_PORT and KASSAN_DB=WFAB_DB (the app never sees the WFAB_* trio),
against a wiped SQLite file — the factory-empty posture of FR-2. Readiness is
polled on GET /api/kvitton until HTTP 200 within 6 s of launch (spec §Context:
enforcing FR-1's 5 s clause with 1 s of poll slack — a service not answerable
inside the window FAILS, it is not tolerated). Traffic is
http://127.0.0.1:<port> only; execution is strictly sequential.

Missing harness env is a loud RuntimeError (never a skip): a suite that skips
silently proves nothing.

All Swedish literals in this file are NFC (composed single code points;
FR-5, Q7). POST bodies are sent as raw UTF-8 (json.dumps ensure_ascii=False)
so request words hit the wire byte-exact, and pinned error copy is asserted
BOTH parsed-equal to the NFC literal and raw-bytes on the response
(b"C3 B6"/"C3 A4" present, NFD marker b"CC 88" absent) per A-9/A-14/E10.
"""

import json as jsonlib
import os
import subprocess
import time

import pytest
import requests

# FR-1: "answering an HTTP request within 5 seconds of launch"; §Context pins
# the poll window at a 6 s hard-fail (5 s + 1 s poll-granularity slack).
READY_TIMEOUT_S = 6.0
POLL_S = 0.05

# ---------------------------------------------------------------------------
# Pinned copy (FR-10 table checks 0-5, FR-10 check 6, FR-16). Every str value
# is the NFC literal (verified: unicodedata.normalize("NFC", x) == x); every
# *_UTF8 value is that literal's authoritative UTF-8 byte form (composed
# single code points: ö = 0xC3 0xB6, å = 0xC3 0xA5, ä = 0xC3 0xA4). Q7 pins
# the flagship RETUR_*_UTF8 against the spec's byte dump.
# ---------------------------------------------------------------------------
ERR_KROPPEN = "kroppen måste vara ett JSON-objekt"
ERR_TYP = "typ måste vara försäljning eller retur"
ERR_BELOPP = "belopp_ore måste vara ett positivt heltal i öre"
ERR_BETALNING = "betalning måste vara kort, swish eller kontant"
ERR_TS = "ts måste vara ett giltigt datum och tid på formatet YYYY-MM-DDTHH:MM:SS"
ERR_TSSENARE = "ts måste vara senare än registrerat kvitto"
ERR_DATUM = "datum måste vara ett giltigt datum på formatet YYYY-MM-DD"

# FR-10 check 6 flagship copy (kontant variant). Its NFC UTF-8 byte form is
# pinned explicitly (spec §FR-10 authoritative byte dump — VERIFIED equal to
# str.encode("utf-8"): the three ö are C3 B6 triples, the one ä in
# försäljning is C3 A4) so a wire escaping non-ASCII or encoding NFD fails
# the containment leg even if the parsed compare somehow passed.
ERR_RETUR_KONTANT = "retur överstiger dagens försäljning för kontant"
ERR_RETUR_KORT = "retur överstiger dagens försäljning för kort"
ERR_RETUR_KONTANT_UTF8 = (b"retur \xc3\xb6verstiger dagens f\xc3\xb6rs\xc3\xa4ljning "
                          b"f\xc3\xb6r kontant")
assert ERR_RETUR_KONTANT.encode("utf-8") == ERR_RETUR_KONTANT_UTF8, \
    "suite self-check: flagship literal must be the NFC composed form"

# NFC words (FR-5): byte-exact composed forms on request AND response.
WORD_FORSALJNING_UTF8 = b"f\xc3\xb6rs\xc3\xa4ljning"
assert "försäljning".encode("utf-8") == WORD_FORSALJNING_UTF8, \
    "suite self-check: word literal must be the NFC composed form"

# U+0308 COMBINING DIAERESIS in UTF-8 (0xCC 0x88) — the NFD marker. No
# response body may ever carry it (Q7: decomposed response = contract fail).
NFD_MARKER = b"\xcc\x88"


class Kassan:
    """Live Kassan handle: base URL, session, process + contract helpers."""

    def __init__(self, app_dir, port, db):
        self.app_dir = app_dir
        self.port = port
        self.db = db
        self.base = "http://127.0.0.1:{}".format(port)
        self.session = requests.Session()
        # Deterministic wire: one request per connection. A 404 route-miss
        # POST may legitimately skip reading its body (routing precedes
        # validation, FR-3); with keep-alive that would poison the SHARED
        # connection and turn a contract-correct 404 into a transport error
        # for the NEXT request. Closing per request removes that harness
        # artifact — the contract is asserted per response, not per socket.
        self.session.headers["Connection"] = "close"
        self._proc = None
        self._log = None

    # -- process management (per-test DB wipe isolation; §Context) ----------

    def wipe_db(self):
        """FR-2: remove the SQLite file and any WAL sidecars outright."""
        for suffix in ("", "-wal", "-shm", "-journal"):
            path = self.db + suffix
            if os.path.exists(path):
                os.remove(path)

    def start(self, wipe=False):
        if wipe:
            self.wipe_db()
        env = os.environ.copy()
        # The app reads ONLY PORT and KASSAN_DB (§Context) — strip the WFAB_*
        # trio so no accidental coupling to harness vars can hide in the app.
        for key in ("WFAB_APP_DIR", "WFAB_PORT", "WFAB_DB"):
            env.pop(key, None)
        env["PORT"] = str(self.port)
        env["KASSAN_DB"] = self.db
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
                r = self.session.get(self.base + "/api/kvitton", timeout=2)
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
        """Stop and start again against the same KASSAN_DB (FR-20), or with
        the file deleted first — the FR-2/FR-14(d) factory-empty reset."""
        self.stop()
        self.start(wipe=wipe_db)

    # -- HTTP helpers --------------------------------------------------------

    def _send(self, method, path, **kw):
        """One transport-level retry on ConnectionError: the harness and the
        bench VM share ephemeral ports, and a single lost connect must not
        turn into a false red. Assertions stay strict — a server that is
        actually DOWN fails the retry too, and any state a half-handled
        request left behind is caught by the pinned status/id/body asserts
        that follow every leg."""
        try:
            return self._request(method, path, **kw)
        except requests.ConnectionError:
            time.sleep(0.1)
            return self._request(method, path, **kw)

    def _request(self, method, path, **kw):
        return self.session.request(method, self.base + path, timeout=10, **kw)

    def get(self, path, **kw):
        return self._send("GET", path, **kw)

    def post(self, path, json=None, data=None, **kw):
        """POST with the body sent as raw UTF-8 (ensure_ascii=False): Swedish
        request words hit the wire as NFC byte sequences, never \\u escapes —
        the NFD-rejection legs (FR-5/Q7) only mean something if the request
        bytes are real bytes."""
        if data is None:
            data = jsonlib.dumps(json, ensure_ascii=False).encode("utf-8") if json is not None else b""
        headers = {"Content-Type": "application/json"}
        headers.update(kw.pop("headers", None) or {})
        return self._send("POST", path, data=data, headers=headers, **kw)

    def other(self, method, path, **kw):
        return self._send(method, path, **kw)

    # -- contract shape assertions (FR-3) -------------------------------------

    def expect_json_ct(self, r):
        """FR-3: every response with a body carries Content-Type:
        application/json (a charset parameter is allowed)."""
        assert r.content, "expected a non-empty body to check Content-Type on"
        ctype = r.headers.get("Content-Type", "")
        assert ctype.split(";")[0].strip().lower() == "application/json", \
            "FR-3: response Content-Type must be application/json, got {!r}".format(ctype)

    def expect_error(self, r, status):
        """FR-3/Q8: <status> with a JSON object of exactly one key "error"
        holding a non-empty string. Returns the error string."""
        assert r.status_code == status, \
            "expected {} got {} (body {!r})".format(status, r.status_code, r.text[:200])
        self.expect_json_ct(r)
        try:
            body = r.json()
        except ValueError:
            raise AssertionError("FR-3: 4xx body must parse as JSON, got {!r}".format(r.content[:200]))
        assert isinstance(body, dict) and set(body) == {"error"}, \
            'FR-3: 4xx body must be an object with exactly one key "error", got {!r}'.format(body)
        err = body["error"]
        assert isinstance(err, str) and err != "", "FR-3: error value must be a non-empty string"
        return err

    def expect_bytes(self, r, status, msg):
        """A-9/A-14/E10/Q7 full pinned-error leg for message `msg`: status;
        FR-3 shape; parsed string == the NFC literal; the raw body contains
        the literal's NFC UTF-8 byte form (so \\u escapes or NFD encoding on
        the wire FAIL); the raw body carries NO NFD combining-diaeresis
        sequence. (The flagship's byte form is additionally pinned
        literal-vs-bytes at import above, per the spec's byte dump.)
        Returns the string."""
        err = self.expect_error(r, status)
        assert err == msg, "pinned copy {!r} != spec literal {!r}".format(err, msg)
        raw = r.content
        wire = msg.encode("utf-8")
        assert wire in raw, \
            "E10: wire must carry the NFC UTF-8 bytes {!r}, raw body {!r}".format(wire, raw[:300])
        assert NFD_MARKER not in raw, \
            "Q7: response bytes carry a decomposed (NFD, CC 88) sequence: {!r}".format(raw[:300])
        return err

    # -- domain helpers -------------------------------------------------------

    def kvitta(self, payload):
        """POST /api/kvitton; returns the raw response (caller asserts)."""
        return self.post("/api/kvitton", json=payload)

    def sale(self, belopp, betalning, ts, typ="försäljning"):
        return self.kvitta({"typ": typ, "belopp_ore": belopp,
                            "betalning": betalning, "ts": ts})

    def kvitton(self):
        return self.get("/api/kvitton")

    def kvitton_json(self):
        return self.kvitton().json()

    def kvitto(self, id_segment):
        return self.get("/api/kvitton/{}".format(id_segment))

    def dagsslut(self, datum=None, **extra):
        params = {}
        if datum is not None:
            params["datum"] = datum
        params.update(extra)
        return self.get("/api/dagsslut", params=params or None)

    def kassan(self):
        return self.get("/api/kassan")

    def reset(self):
        return self.post("/api/seed/reset")


def empty_report(datum):
    """FR-17 report shape with every number zero and `datum` echoed (A-1/A-6)."""
    return {"datum": datum,
            "antal": {"salu": 0, "retur": 0},
            "salu": {"kort": 0, "swish": 0, "kontant": 0},
            "retur": {"kort": 0, "swish": 0, "kontant": 0},
            "netto": {"kort": 0, "swish": 0, "kontant": 0},
            "summa_salu": 0, "summa_retur": 0, "summa_netto": 0,
            "kassa_rorelse": 0}


def assert_kvitto_row(body, **expect):
    """FR-7/FR-4: exact key set, JSON-int id/belopp (bool is NOT an int),
    then the caller's field expectations."""
    assert isinstance(body, dict), "FR-7: kvitto must be a JSON object, got {!r}".format(body)
    assert set(body) == {"id", "typ", "belopp_ore", "betalning", "ts"}, \
        "FR-7: kvitto key set must be exactly id/typ/belopp_ore/betalning/ts, got {!r}".format(sorted(body))
    assert type(body["id"]) is int and type(body["belopp_ore"]) is int, \
        "FR-4/FR-7: id and belopp_ore must be JSON integers, got {!r} / {!r}".format(
            body["id"], body["belopp_ore"])
    for k, v in expect.items():
        assert body[k] == v, "kvitto field {}={!r}, expected {!r}".format(k, body[k], v)


def assert_json_ints(body, where):
    """FIX-1 (FR-4 / FR-17 / FR-18): every monetary/count leaf of a
    dagsslut report or kassan drawer body must be a JSON INTEGER — checked
    with `type(v) is int`, which excludes bool (Q1: true/false are not
    integers) and excludes float (FR-4: "Money is an integer number of ÖRE
    on the wire everywhere"; FR-17: "All values are JSON integers; zero is
    0, never \"0\""). Dict equality alone cannot pin this: an implementation
    whose sums pass through float (kr-float conversion, round(), a float
    SUM) answers 36049.0 / 10001.0 and `json.loads("36049.0") == 36049` is
    True — the float hides behind dict equality. Strings (the echoed
    `datum`) are not numbers: their exact values are owned by the equality
    pin, so they pass through untouched here."""
    if isinstance(body, dict):
        leaves = body.values()
    elif isinstance(body, list):
        leaves = body
    elif isinstance(body, str):
        return
    else:
        assert type(body) is int, \
            "FR-4/FR-17: {} must carry JSON integers everywhere, got {!r} (type {!r})".format(
                where, body, type(body).__name__)
        return
    for leaf in leaves:
        assert_json_ints(leaf, where)


# ---------------------------------------------------------------------------
# Spec §Data worked example — the deterministic öre arithmetic every claim is
# checked against. 24 steps; step 23 (restart) and step 24 (S8, id 12 after
# restart) live in test_restart.py. Every refused step records NOTHING and
# consumes NO id (FR-12/FR-14(a); the 11 refused POSTs are steps
# 5,7,8,11,14,16,18,19,20,21,22).
# ---------------------------------------------------------------------------
WORKED_STEPS = [
    # (label, payload, expected status, pinned error, expected created row)
    ("1 (S1)", {"typ": "försäljning", "belopp_ore": 25050, "betalning": "kort",
                "ts": "2026-03-09T09:00:05"}, 201, None,
     {"id": 1, "typ": "försäljning", "belopp_ore": 25050, "betalning": "kort",
      "ts": "2026-03-09T09:00:05"}),
    ("2 (S2)", {"typ": "försäljning", "belopp_ore": 10000, "betalning": "kontant",
                "ts": "2026-03-09T10:12:00"}, 201, None,
     {"id": 2, "typ": "försäljning", "belopp_ore": 10000, "betalning": "kontant",
      "ts": "2026-03-09T10:12:00"}),
    ("3 (S3)", {"typ": "försäljning", "belopp_ore": 999, "betalning": "swish",
                "ts": "2026-03-09T11:30:00"}, 201, None,
     {"id": 3, "typ": "försäljning", "belopp_ore": 999, "betalning": "swish",
      "ts": "2026-03-09T11:30:00"}),
    ("4 (S4)", {"typ": "försäljning", "belopp_ore": 4575, "betalning": "kontant",
                "ts": "2026-03-10T00:00:00"}, 201, None,
     {"id": 4, "typ": "försäljning", "belopp_ore": 4575, "betalning": "kontant",
      "ts": "2026-03-10T00:00:00"}),  # MIDNIGHT PROBE (FR-11/E1)
    ("5 (R1)", {"typ": "retur", "belopp_ore": 4576, "betalning": "kontant",
                "ts": "2026-03-10T00:05:00"}, 409, ERR_RETUR_KONTANT, None),  # net+1 (E2)
    ("6 (R2)", {"typ": "retur", "belopp_ore": 4575, "betalning": "kontant",
                "ts": "2026-03-10T00:06:00"}, 201, None,
     {"id": 5, "typ": "retur", "belopp_ore": 4575, "betalning": "kontant",
      "ts": "2026-03-10T00:06:00"}),  # b == net is legal (FR-12)
    ("7 (R3)", {"typ": "retur", "belopp_ore": 1, "betalning": "kontant",
                "ts": "2026-03-10T00:07:00"}, 409, ERR_RETUR_KONTANT, None),  # net 0, gross 4575 (E3)
    ("8 (R4)", {"typ": "retur", "belopp_ore": 1, "betalning": "kort",
                "ts": "2026-03-10T00:08:00"}, 409, ERR_RETUR_KORT, None),  # per-type net (E4)
    ("9 (S5)", {"typ": "försäljning", "belopp_ore": 5000, "betalning": "kort",
                "ts": "2026-03-10T08:00:00"}, 201, None,
     {"id": 6, "typ": "försäljning", "belopp_ore": 5000, "betalning": "kort",
      "ts": "2026-03-10T08:00:00"}),
    ("10 (R5)", {"typ": "retur", "belopp_ore": 2000, "betalning": "kort",
                 "ts": "2026-03-10T09:00:00"}, 201, None,
     {"id": 7, "typ": "retur", "belopp_ore": 2000, "betalning": "kort",
      "ts": "2026-03-10T09:00:00"}),  # kort net 5000-2000=3000
    ("11 (R6)", {"typ": "retur", "belopp_ore": 3001, "betalning": "kort",
                 "ts": "2026-03-10T10:00:00"}, 409, ERR_RETUR_KORT, None),  # 3001 > 3000 (E2)
    ("12 (R7)", {"typ": "retur", "belopp_ore": 3000, "betalning": "kort",
                 "ts": "2026-03-10T10:01:00"}, 201, None,
     {"id": 8, "typ": "retur", "belopp_ore": 3000, "betalning": "kort",
      "ts": "2026-03-10T10:01:00"}),  # equality again, net -> 0
    ("13 (S6)", {"typ": "försäljning", "belopp_ore": 1, "betalning": "kontant",
                 "ts": "2026-03-10T23:59:59"}, 201, None,
     {"id": 9, "typ": "försäljning", "belopp_ore": 1, "betalning": "kontant",
      "ts": "2026-03-10T23:59:59"}),  # end-of-day probe (E1)
    ("14 (R8)", {"typ": "retur", "belopp_ore": 1, "betalning": "kontant",
                 "ts": "2026-03-11T08:00:00"}, 409, ERR_RETUR_KONTANT, None),  # cross-day (E5)
    ("15 (S7)", {"typ": "försäljning", "belopp_ore": 500, "betalning": "kontant",
                 "ts": "2026-03-11T08:30:00"}, 201, None,
     {"id": 10, "typ": "försäljning", "belopp_ore": 500, "betalning": "kontant",
      "ts": "2026-03-11T08:30:00"}),
    ("16 (R9)", {"typ": "retur", "belopp_ore": 501, "betalning": "kontant",
                 "ts": "2026-03-11T09:00:00"}, 409, ERR_RETUR_KONTANT, None),  # 501 > 500 (E2)
    ("17 (R10)", {"typ": "retur", "belopp_ore": 500, "betalning": "kontant",
                  "ts": "2026-03-11T09:15:00"}, 201, None,
     {"id": 11, "typ": "retur", "belopp_ore": 500, "betalning": "kontant",
      "ts": "2026-03-11T09:15:00"}),  # net -> 0; last ts now 03-11T09:15:00
    ("18 (X1)", {"typ": "retur", "belopp_ore": -100, "betalning": "klarna",
                 "ts": "2026-03-11T10:00:00"}, 400, ERR_BELOPP, None),  # check 2 beats 3 and 6 (E6)
    ("19 (X2)", {"typ": "retur", "belopp_ore": 10, "betalning": "kontant",
                 "ts": "2026-02-30T10:00:00"}, 400, ERR_TS, None),  # check 4 beats 5 and 6 (E6)
    ("20 (X3)", {"typ": "retur", "belopp_ore": 99999, "betalning": "kontant",
                 "ts": "2026-03-01T00:00:00"}, 409, ERR_TSSENARE, None),  # check 5 beats 6 (E6)
    ("21 (X4)", {"typ": "salu", "belopp_ore": 1, "betalning": "kort",
                 "ts": "2026-03-11T11:00:00"}, 400, ERR_TYP, None),  # "salu" is not a word
    ("22 (X5)", {"typ": "försäljning", "belopp_ore": 700, "betalning": "kort",
                 "ts": "2026-03-11T09:15:00"}, 409, ERR_TSSENARE, None),  # ts EQUAL to last (FR-13)
]

# Pinned dagsslut reports after step 22 (spec §Data "Dagsslut reports"):
REPORT_0309 = {"datum": "2026-03-09",
               "antal": {"salu": 3, "retur": 0},
               "salu": {"kort": 25050, "swish": 999, "kontant": 10000},
               "retur": {"kort": 0, "swish": 0, "kontant": 0},
               "netto": {"kort": 25050, "swish": 999, "kontant": 10000},
               "summa_salu": 36049, "summa_retur": 0, "summa_netto": 36049,
               "kassa_rorelse": 10000}
REPORT_0310 = {"datum": "2026-03-10",
               "antal": {"salu": 3, "retur": 3},
               "salu": {"kort": 5000, "swish": 0, "kontant": 4576},
               "retur": {"kort": 5000, "swish": 0, "kontant": 4575},
               "netto": {"kort": 0, "swish": 0, "kontant": 1},
               "summa_salu": 9576, "summa_retur": 9575, "summa_netto": 1,
               "kassa_rorelse": 1}
REPORT_0311 = {"datum": "2026-03-11",
               "antal": {"salu": 1, "retur": 1},
               "salu": {"kort": 0, "swish": 0, "kontant": 500},
               "retur": {"kort": 0, "swish": 0, "kontant": 500},
               "netto": {"kort": 0, "swish": 0, "kontant": 0},
               "summa_salu": 500, "summa_retur": 500, "summa_netto": 0,
               "kassa_rorelse": 0}


def replay(srv, through=22):
    """Replay §Data worked-example steps 1..`through` in order against the
    live (factory-empty) service, asserting EVERY pinned status, response
    body and error copy (A-3; refused steps assert FR-3 shape, the NFC raw-
    wire leg and that nothing was recorded — A-16's gap-free id set).
    Returns the list from GET /api/kvitton after the replay."""
    recorded = 0
    for (label, payload, status, err, row) in WORKED_STEPS[:through]:
        r = srv.kvitta(payload)
        if status >= 400:
            srv.expect_bytes(r, status, err)
            after = srv.kvitton_json()
            assert len(after) == recorded, \
                "step {} refused ({} {}) yet the ledger grew to {} rows — a refused POST records nothing (FR-10/FR-12/FR-14(a))".format(
                    label, status, err, len(after))
        else:
            assert r.status_code == 201, \
                "step {} ({}) expected 201, got {} body {!r}".format(label, payload["ts"], r.status_code, r.text[:200])
            srv.expect_json_ct(r)
            assert_kvitto_row(r.json(), **row)
            recorded += 1
    return srv.kvitton_json()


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
    """One live service per test on a wiped (factory-empty) DB — per-test DB
    wipe isolation (FR-2); tests are order-independent."""
    app_dir, port, db = _wfab_env()
    if not os.path.isdir(app_dir) or not os.path.isfile(os.path.join(app_dir, "app.py")):
        raise RuntimeError("WFAB_APP_DIR={} contains no app.py".format(app_dir))
    kassan = Kassan(app_dir, port, db)
    kassan.start(wipe=True)
    yield kassan
    kassan.stop()
