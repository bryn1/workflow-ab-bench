"""GREEN suite input: proves the harness passed the WFAB_* trio.

Executed only in a SUB-process by harness.runner.run_suite (see tests/
test_runner.py); collect_ignore keeps it out of the harness suite itself.
"""
import os


def test_env_trio_present():
    for name in ("WFAB_APP_DIR", "WFAB_PORT", "WFAB_DB"):
        assert os.environ.get(name), "%s missing from the harness env" % name
    assert os.environ["WFAB_PORT"].isdigit()
    # stand in for the app creating its DB at the pinned scratch path
    with open(os.environ["WFAB_DB"], "w") as fh:
        fh.write("created-by-this-run")
