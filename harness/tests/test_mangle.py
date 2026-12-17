"""T14 red-check + report-mangle contract tests.

The planted-bad RED demo (fleet rule: a gate that never went red is not a
gate): an UNMANGLED sample report embedding a 48-char sealed-body line makes
`assert_report_clean` go RED; the mangled report of the same raw input goes
GREEN. Both directions are asserted here, and tools/t14_demo.py prints the
same red/green pair for the setup evidence.
"""
import pytest

from harness import mangle

SEALED_BODY = (
    "import pytest\n"
    "\n"
    "MARKER = 'bravo charlie delta echo foxtrot golf hotel india juliett'\n"
    "\n"
    "def test_sealed_leg():\n"
    "    assert MARKER == client.get_expected()\n"
)
SEALED = {"test_sealed_leg_file.py": SEALED_BODY}
MARKER_LINE = "bravo charlie delta echo foxtrot golf hotel india juliett"
NODEID = "test_sealed_leg_file.py::test_sealed_leg"

RAW_UNMANGLED = {
    "exit_status": 1,
    "records": [{
        "nodeid": NODEID, "when": "call", "outcome": "failed", "duration": 0.1,
        "message": "AssertionError: assert %r == 'got'" % (MARKER_LINE,),
        "longrepr": "def test_sealed_leg():\n    assert MARKER == client.get_expected()\n"
                    "E       assert %r == 'got'" % (MARKER_LINE,),
    }],
}


def test_red_check_goes_red_on_unmangled_sample():
    """PLANTED-BAD RED: a report still carrying longrepr text is refused."""
    with pytest.raises(mangle.MangleLeak) as excinfo:
        mangle.assert_report_clean(RAW_UNMANGLED, SEALED, mangle.nodeid_terms(NODEID))
    assert "test_sealed_leg_file.py" in str(excinfo.value)


def test_mangled_report_of_the_same_raw_input_is_green():
    report = mangle.build_sandbox_report(RAW_UNMANGLED, 1, SEALED)
    # contract shape: exit code + id/status + message ONLY
    assert set(report) == {"exit_code", "tests"}
    assert report["exit_code"] == 1
    (row,) = report["tests"]
    assert row["nodeid"] == NODEID and row["status"] == "failed"
    # the leaky message was dropped whole, so nothing oracle-shaped remains
    assert row["message"] is None
    mangle.assert_report_clean(report, SEALED, mangle.nodeid_terms(NODEID))


def test_clean_short_message_survives_the_filter():
    raw = {"exit_status": 1, "records": [{
        "nodeid": "test_other.py::test_small", "when": "call", "outcome": "failed",
        "duration": 0.0, "message": "assert 1 == 2", "longrepr": "assert 1 == 2",
    }]}
    report = mangle.build_sandbox_report(raw, 1, SEALED)
    assert report["tests"][0]["message"] == "assert 1 == 2"


def test_nodeid_names_do_not_count_as_overlap():
    """A long test-name shared between nodeid and the file body is contract data."""
    nodeid = "test_sealed_leg_file.py::test_a_very_long_test_name_shared_with_body"
    body = "def test_a_very_long_test_name_shared_with_body():\n    pass\n"
    report = {"exit_code": 0, "tests": [{"nodeid": nodeid, "status": "passed",
                                         "message": None}]}
    mangle.assert_report_clean(report, {"test_sealed_leg_file.py": body},
                               mangle.nodeid_terms(nodeid))


def test_one_line_collapses_and_caps():
    assert mangle.one_line("a\n b  c") == "a b c"
    assert len(mangle.one_line("x" * 1000)) == mangle.MSG_CAP
    assert mangle.one_line(None) is None


def test_rollup_status_precedence():
    records = [
        {"nodeid": "f.py::a", "when": "setup", "outcome": "passed", "duration": 1},
        {"nodeid": "f.py::a", "when": "call", "outcome": "failed", "duration": 2,
         "message": "boom", "longrepr": "boom"},
        {"nodeid": "f.py::b", "when": "setup", "outcome": "failed", "duration": 0.5,
         "message": None, "longrepr": "fixture error"},
        {"nodeid": "f.py::c", "when": "call", "outcome": "skipped", "duration": 0},
    ]
    rows = mangle.rollup_statuses(records)
    assert rows["f.py::a"]["status"] == "failed"
    assert rows["f.py::a"]["duration"] == 3.0
    assert rows["f.py::b"]["status"] == "error"
    assert rows["f.py::c"]["status"] == "skipped"
