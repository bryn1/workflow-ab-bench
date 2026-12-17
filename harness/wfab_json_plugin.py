"""Raw per-test JSON report writer — the ONLY report plugin the runner mounts.

Loaded with `-p wfab_json_plugin` (harness dir on PYTHONPATH) so the sealed
suites stay untouched; nothing is added to their tree. It writes the RAW
report — nodeid, per-phase outcome, duration and the FULL longrepr — to the
file named by env WFAB_JSON_REPORT. This file is harness-private
(runs/<run_id>/private/); the sandbox-facing report is produced from it by
harness.mangle under the report-mangle contract (§Scheduling phase 2, T14).
Raw must keep longrepr/message so the mangle step can decide per-message
whether a one-line failure message survives the zero-overlap filter.
"""
import json
import os

_RECORDS = []


def _longrepr_parts(report):
    """Split a report's longrepr into (raw_text, crash_message) or (None, None).

    Handles both plain-string longreprs and ExceptionInfo-style objects with a
    reprcrash (pytest >= 7 object form), so the mangle step has a one-line
    candidate even when tracebacks are rendered as objects.
    """
    longrepr = report.longrepr
    if longrepr is None:
        return None, None
    raw = longrepr if isinstance(longrepr, str) else str(longrepr)
    message = None
    reprcrash = getattr(longrepr, "reprcrash", None)
    if reprcrash is not None:
        message = getattr(reprcrash, "message", None)
        if message is not None:
            message = str(message)
    return raw, message


def pytest_runtest_logreport(report):
    raw, message = _longrepr_parts(report)
    _RECORDS.append(
        {
            "nodeid": report.nodeid,
            "when": report.when,
            "outcome": report.outcome,
            "duration": report.duration,
            "longrepr": raw,
            "message": message,
        }
    )


def pytest_collectreport(report):
    """Collect errors as one error record per failed collector (exit-2 class).

    The runner grades exit code only, but the raw report should still show WHY
    a collection broke for the harness-side operator (never for the sandbox).
    """
    if report.outcome == "failed":
        _RECORDS.append(
            {
                "nodeid": report.nodeid,
                "when": "collect",
                "outcome": "error",
                "duration": report.duration,
                "longrepr": str(report.longrepr) if report.longrepr is not None else None,
                "message": None,
            }
        )


def pytest_sessionfinish(session, exitstatus):
    out_path = os.environ.get("WFAB_JSON_REPORT")
    if not out_path:
        return
    payload = {
        "exit_status": int(exitstatus),
        "records": _RECORDS,
    }
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
