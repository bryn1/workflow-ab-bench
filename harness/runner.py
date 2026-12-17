"""One sealed-suite RUN boundary (protocol §Scheduling phases 2-3, §Oracle).

Given (run_id, task_id, arm, app_dir): fresh WFAB_DB under runs/<run_id>/, a
free loopback port, and pytest invoked over the harness-side sealed suite with
cwd = suite dir and the WFAB_* trio in env (the convention proven by the green
legs' conftests: tests-sealed/T01/conftest.py + T04/conftest.py — the door
token posture is pinned inside the sealed conftest itself, never here).

Grading is EXIT-CODE-ONLY: 0 green, 1 assertion failures; exit 2/3/4/5 or a
per-run timeout is the harness-error class (N-F3) -> exactly ONE bounded
re-run with backoff, logged in notes, NEVER an arm fail. The RAW plugin JSON
report (longrepr included) lands under runs/<run_id>/private/; the sandbox-
facing report is written through the report-mangle contract (harness.mangle)
— the only artifact allowed to leave toward a fixer prompt.

T13 phase-1 assertion: the sealed suite never lives inside the
agent-reachable sandbox; this runner refuses a suite under app_dir or a
sandbox containing a tests-sealed/ directory.
"""
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from . import mangle, sealcheck

HERE = Path(__file__).resolve().parent

ARM_RESULT = {0: "green", 1: "arm_fail"}
HARNESS_ERROR_EXITS = {2, 3, 4, 5}  # interrupted / internal / usage / no-tests


class SealedInsideSandbox(Exception):
    """T13 phase-1 violation: sealed tests reachable from the agent sandbox."""


class HarnessError(Exception):
    """Non-assertion outcome: bounded re-run, never an arm fail."""


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def assert_sealed_outside_sandbox(suite_dir, app_dir):
    suite = Path(suite_dir).resolve()
    app = Path(app_dir).resolve()
    if app in suite.parents or suite == app:
        raise SealedInsideSandbox("sealed suite %s is inside the agent-reachable "
                                  "sandbox %s" % (suite, app))
    for path in app.rglob("tests-sealed"):
        if path.is_dir():
            raise SealedInsideSandbox("tests-sealed/ found inside sandbox: %s" % path)


def sealed_texts(suite_dir):
    """{file name: body} of the sealed suite — harness-side input for the
    mangle overlap filter only; never serialized into a sandbox report."""
    out = {}
    for path in sorted(Path(suite_dir).glob("*.py")):
        out[path.name] = path.read_text(encoding="utf-8", errors="replace")
    return out


def _attempt(run_id, label, attempt, suite_dir, app_dir, runs_root, port, db_path,
             raw_path, timeout):
    env = dict(os.environ)
    env.update({
        "WFAB_APP_DIR": str(app_dir),
        "WFAB_PORT": str(port),
        "WFAB_DB": str(db_path),
        "WFAB_JSON_REPORT": str(raw_path),
        "PYTHONPATH": str(HERE) + os.pathsep + env.get("PYTHONPATH", ""),
        "PYTHONDONTWRITEBYTECODE": "1",  # no __pycache__ into the sealed suite dir
    })
    for stale in ("PYTEST_ADDOPTS", "PYTEST_CURRENT_TEST"):
        env.pop(stale, None)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()  # fresh WFAB_DB per run boundary
    argv = [sys.executable, "-m", "pytest", "-p", "wfab_json_plugin",
            "-p", "no:cacheprovider", "--confcutdir", str(suite_dir),
            "--tb=no", "-q", "."]
    timed_out = False
    try:
        proc = subprocess.run(argv, cwd=str(suite_dir), env=env,
                              capture_output=True, text=True, timeout=timeout)
        exit_code, stdout = proc.returncode, proc.stdout
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        exit_code, stdout = None, (exc.stdout or b"").decode("utf-8", "replace")
    if not raw_path.exists():
        timed_out = True  # pytest died before sessionfinish: not gradeable
    return {"attempt": attempt, "label": label, "port": port,
            "exit_code": exit_code, "timed_out": timed_out,
            "raw_report": raw_path, "stdout_tail": stdout[-2000:]}


def run_suite(run_id, task_id, suite_dir, app_dir, runs_root, *,
              timeout=900, backoff=5.0, label="t1", lock=None):
    """Execute one suite boundary with at most one bounded harness-error re-run.

    Returns a result dict: {classification, exit_code, failed, tests,
    durations, sandbox_report, raw_report, attempts, notes}. `classification`
    is green | arm_fail | harness_error. With `lock` (parsed tests.lock) the
    run is hash-verified first — mismatch refuses the run (SealMismatch).
    """
    suite_dir, app_dir, runs_root = Path(suite_dir), Path(app_dir), Path(runs_root)
    assert_sealed_outside_sandbox(suite_dir, app_dir)
    if lock is not None:
        sealcheck.verify(task_id, suite_dir, lock)
    run_dir = runs_root / run_id
    texts = sealed_texts(suite_dir)
    notes = []
    attempts = 0
    last = None
    for attempt in (1, 2):
        if attempt == 2:
            time.sleep(backoff)
            notes.append("harness-error re-run (bounded x1, N-F3)")
        attempts = attempt
        tag = "%s-a%d" % (label, attempt)
        last = _attempt(run_id, tag, attempt, suite_dir, app_dir, runs_root,
                        free_port(), run_dir / ("wfab-%s.db" % tag),
                        run_dir / "private" / ("%s.raw.json" % tag), timeout)
        if last["exit_code"] in ARM_RESULT:
            break
        notes.append("attempt %d: %s (exit %s) -> harness-error class, never arm fail"
                     % (attempt, "timeout" if last["timed_out"] else "exit code",
                        last["exit_code"]))
    classification = ARM_RESULT.get(last["exit_code"], "harness_error")
    if last["raw_report"].exists():
        with open(last["raw_report"], encoding="utf-8") as fh:
            raw = json.load(fh)
    else:  # pytest died before sessionfinish: gradeable only as harness-error
        raw = {"exit_status": last["exit_code"], "records": []}
    rows = mangle.rollup_statuses(raw["records"])
    sandbox_report = mangle.build_sandbox_report(raw, last["exit_code"], texts)
    report_path = run_dir / ("%s.report.json" % tag)
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(sandbox_report, fh, ensure_ascii=False, indent=1)
    return {
        "run_id": run_id, "task_id": task_id, "label": tag,
        "classification": classification, "exit_code": last["exit_code"],
        "failed": sum(1 for r in rows.values() if r["status"] == "failed"),
        "tests": {node: row["status"] for node, row in rows.items()},
        "durations": {node: row["duration"] for node, row in rows.items()},
        "sandbox_report": sandbox_report, "sandbox_report_path": str(report_path),
        "raw_report": str(last["raw_report"]), "attempts": attempts,
        "notes": "; ".join(n for n in notes if n),
    }
