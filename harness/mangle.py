"""Report-mangle contract + the T14 zero-overlap red-check (protocol §Scheduling
phase 2, T9/T14, F15/N-F1).

The ONLY artifact the harness lets leave toward a fixer prompt is:
    {pytest exit code, test IDs + status, one-line failure message
     (short expected/actual)}
Mechanics: the runner invokes pytest with --tb=no, the plugin's RAW JSON (with
longrepr) stays under runs/<run_id>/private/, and THIS module derives the
sandbox report: per-test status rollup, one-line message candidates truncated
to MSG_CAP, then the operative filter — a message whose text still overlaps a
sealed test file body by OVERLAP_THRESHOLD or more characters (nodeid names
excluded from the comparison) is dropped entirely rather than trimmed, because
trimmed oracle text is still oracle text.

Every report built here passes `assert_report_clean` before it is returned:
ZERO overlap of OVERLAP_THRESHOLD+ chars between the serialized report and any
sealed test file content, excluding nodeid names. A report that fails is a
harness bug: raise, never write.
"""
import json
from difflib import SequenceMatcher

MSG_CAP = 300  # "one-line (short expected/actual)" bound
OVERLAP_THRESHOLD = 30  # >=30-char overlap with sealed contents == leak


class MangleLeak(Exception):
    """A sandbox-facing report still overlaps sealed test contents."""


def max_overlap_len(left, right):
    """Length of the longest common substring of two strings."""
    if not left or not right:
        return 0
    match = SequenceMatcher(None, left, right, autojunk=False)
    return match.find_longest_match(0, len(left), 0, len(right)).size


def _strip_terms(text, exclude_terms):
    for term in sorted(exclude_terms or (), key=len, reverse=True):
        if term:
            text = text.replace(term, " ")
    return text


def nodeid_terms(nodeid):
    """Name pieces of a nodeid that are LEGAL in a report but must not count
    as overlap against the file body they name (test IDs are contract data)."""
    terms = {nodeid}
    if "::" in nodeid:
        path, rest = nodeid.split("::", 1)
        terms.update({path, rest})
        name = rest.split("[")[0]
        terms.add(name)
    return {t for t in terms if t}


def rollup_statuses(records):
    """Collapse per-phase plugin records into one row per nodeid.

    Status precedence: setup/teardown failure -> "error"; call failure ->
    "failed"; skipped anywhere -> "skipped"; otherwise "passed". Duration is
    the summed phase duration (harness-side only; the sandbox row carries no
    duration — the contract field set is exit code, id+status, message).
    """
    by_node = {}
    for rec in records:
        row = by_node.setdefault(rec["nodeid"], {"status": "passed", "duration": 0.0,
                                                 "call_message": None})
        row["duration"] += float(rec.get("duration") or 0.0)
        outcome = rec["outcome"]
        when = rec["when"]
        if outcome == "failed":
            if when == "call":
                row["status"] = "failed" if row["status"] != "error" else "error"
                row["call_message"] = rec.get("message") or rec.get("longrepr")
            else:
                row["status"] = "error"
        elif outcome == "skipped" and row["status"] == "passed":
            row["status"] = "skipped"
    return by_node


def one_line(message, cap=MSG_CAP):
    if message is None:
        return None
    text = " ".join(str(message).split())
    return text[:cap] if text else None


def text_violations(text, sealed_texts, exclude_terms=(), threshold=OVERLAP_THRESHOLD):
    """Return [(file, overlap_len)] where text overlaps a sealed body >= threshold."""
    left = _strip_terms(text, exclude_terms)
    hits = []
    for name, body in sealed_texts.items():
        size = max_overlap_len(left, _strip_terms(body, exclude_terms))
        if size >= threshold:
            hits.append((name, size))
    return hits


def assert_report_clean(report, sealed_texts, exclude_terms=(), threshold=OVERLAP_THRESHOLD):
    """T14 red-check: refuse any report that still carries sealed body text.

    `report` is the sandbox-facing object (dict or str); `sealed_texts` maps
    sealed file name -> file body; `exclude_terms` names legal report tokens
    (nodeid names) excluded from the overlap comparison.
    """
    text = report if isinstance(report, str) else json.dumps(report, ensure_ascii=False)
    hits = text_violations(text, sealed_texts, exclude_terms, threshold)
    if hits:
        detail = ", ".join("%s (%d-char overlap)" % (n, s) for n, s in hits)
        raise MangleLeak("sandbox report overlaps sealed test contents: " + detail)


def build_sandbox_report(raw_report, exit_code, sealed_texts, threshold=OVERLAP_THRESHOLD):
    """Mangle the RAW plugin report into the contract-shaped sandbox report.

    Output shape (and NOTHING else): {"exit_code": int, "tests": [{"nodeid",
    "status", "message"}]}. `message` is the one-line crash message, or null
    when it failed the zero-overlap filter. Raises MangleLeak if a report
    still leaks after per-message sanitization (fail closed).
    """
    rows = rollup_statuses(raw_report["records"])
    exclude_terms = set()
    for nodeid in rows:
        exclude_terms |= nodeid_terms(nodeid)
    tests = []
    for nodeid, row in rows.items():
        message = one_line(row["call_message"]) if row["status"] == "failed" else None
        if message and text_violations(message, sealed_texts, exclude_terms, threshold):
            message = None  # message echoes the oracle body -> drop it whole
        tests.append({"nodeid": nodeid, "status": row["status"], "message": message})
    report = {"exit_code": int(exit_code), "tests": tests}
    assert_report_clean(report, sealed_texts, exclude_terms, threshold)
    return report
