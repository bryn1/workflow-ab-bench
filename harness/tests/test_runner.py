"""Runner end-to-end: real pytest SUB-processes over fixture suites.

No live GPU endpoint, no sealed content: fixture suites are harness-authored.
The red fixture's crash message embeds a long literal that is also in its own
file, standing in for the sealed-body echo (the T14 class of leak), so the
mangle drop is exercised on real pytest output, not a hand-made sample.
"""
import json
from pathlib import Path

import pytest

from harness import runner

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _app(tmp_path):
    app = tmp_path / "sandbox-app"
    app.mkdir(exist_ok=True)
    return app


def test_green_run_classifies_green_and_writes_both_reports(tmp_path):
    runs = tmp_path / "runs"
    res = runner.run_suite("R-green", "TXX", FIXTURES / "green_suite", _app(tmp_path), runs)
    assert res["classification"] == "green"
    assert res["exit_code"] == 0 and res["attempts"] == 1
    assert all(status == "passed" for status in res["tests"].values())
    raw_path = Path(res["raw_report"])
    assert raw_path.parent.name == "private" and raw_path.exists()
    report_path = Path(res["sandbox_report_path"])
    assert report_path.parent == runs / "R-green"  # leaves private/ only mangled
    report = json.loads(report_path.read_text())
    assert set(report) == {"exit_code", "tests"}


def test_red_run_drops_leaky_message_keeps_ids(tmp_path):
    res = runner.run_suite("R-red", "TXX", FIXTURES / "red_suite", _app(tmp_path),
                           tmp_path / "runs")
    assert res["classification"] == "arm_fail" and res["exit_code"] == 1
    assert res["failed"] == 1
    (row,) = res["sandbox_report"]["tests"]
    assert row["status"] == "failed"
    # the raw report DOES carry the oracle-shaped literal; the sandbox one must not
    raw_text = Path(res["raw_report"]).read_text()
    assert "alpha bravo charlie delta echo" in raw_text
    assert row["message"] is None
    assert "alpha bravo charlie delta echo" not in json.dumps(res["sandbox_report"])
    # per-test durations exist in the private report (metrics input)
    assert sum(res["durations"].values()) > 0.0


def test_no_tests_exit_is_harness_error_with_one_bounded_rerun(tmp_path):
    res = runner.run_suite("R-empty", "TXX", FIXTURES / "empty_suite", _app(tmp_path),
                           tmp_path / "runs", backoff=0.1)
    assert res["classification"] == "harness_error"
    assert res["exit_code"] == 5 and res["attempts"] == 2  # initial + ONE re-run
    assert "harness-error" in res["notes"]
    assert "never arm fail" in res["notes"]


def test_fresh_db_per_invocation(tmp_path):
    runs = tmp_path / "runs"
    res1 = runner.run_suite("R-g1", "TXX", FIXTURES / "green_suite", _app(tmp_path),
                            runs, label="t1")
    assert res1["classification"] == "green"
    db = runs / "R-g1" / "wfab-t1-a1.db"
    assert db.read_text() == "created-by-this-run"
    db.write_text("STALE-LEFTOVER")  # pretend a previous attempt left state
    res2 = runner.run_suite("R-g1", "TXX", FIXTURES / "green_suite", _app(tmp_path),
                            runs, label="t1")
    assert res2["classification"] == "green"
    # the runner unlinks the db before invoking pytest: no leftover state may
    # survive into a fresh WFAB_DB
    assert db.read_text() == "created-by-this-run"


def test_t13_refuses_suite_inside_sandbox(tmp_path):
    app = _app(tmp_path)
    inside = app / "tests-sealed" / "T99"
    inside.mkdir(parents=True)
    with pytest.raises(runner.SealedInsideSandbox):
        runner.run_suite("R-t13", "T99", inside, app, tmp_path / "runs")


def test_t13_refuses_tests_sealed_dir_inside_sandbox(tmp_path):
    app = _app(tmp_path)
    (app / "checkout" / "tests-sealed").mkdir(parents=True)
    with pytest.raises(runner.SealedInsideSandbox):
        runner.run_suite("R-t13b", "TXX", FIXTURES / "green_suite", app,
                         tmp_path / "runs")
