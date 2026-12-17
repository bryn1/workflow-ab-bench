"""T14 planted-bad red/green demo — the gate's proof that it can go RED.

Run from the repo root:  python3 harness/tools/t14_demo.py
Prints the SAME check (harness.mangle.assert_report_clean) run over
(1) an UNMANGLED sample report (raw longrepr text as pytest produced it) ->
RED with the overlapping file named, and (2) the mangled report the harness
would write for the same raw input -> GREEN, message dropped. Exit code is
0 only when red went red and green went green.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1].parent))

from harness import mangle  # noqa: E402

SEALED = {"test_sealed_leg_file.py": (
    "import pytest\n\n"
    "MARKER = 'bravo charlie delta echo foxtrot golf hotel india juliett'\n\n"
    "def test_sealed_leg():\n"
    "    assert MARKER == client.get_expected()\n")}
NODEID = "test_sealed_leg_file.py::test_sealed_leg"
RAW = {"exit_status": 1, "records": [{
    "nodeid": NODEID, "when": "call", "outcome": "failed", "duration": 0.1,
    "message": "AssertionError: assert 'bravo charlie delta echo foxtrot golf "
               "hotel india juliett' == 'got'",
    "longrepr": "    assert MARKER == client.get_expected()\nE       assert "
                "'bravo charlie delta echo foxtrot golf hotel india juliett' == 'got'"}]}


def main():
    terms = mangle.nodeid_terms(NODEID)
    print("== sample sealed body (harness-side only) ==")
    print(SEALED["test_sealed_leg_file.py"])

    print("== RED: unmangled sample through the T14 check ==")
    try:
        mangle.assert_report_clean(RAW, SEALED, terms)
    except mangle.MangleLeak as exc:
        print("RED (refused as required):", exc)
    else:
        print("BAD: gate stayed GREEN on an unmangled report"); return 1

    print("== GREEN: mangled report of the same raw input ==")
    report = mangle.build_sandbox_report(RAW, 1, SEALED)
    mangle.assert_report_clean(report, SEALED, terms)
    print("GREEN (contract-clean):", json.dumps(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
