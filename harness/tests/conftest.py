"""Shared bootstrap for the harness unit tests.

- makes `import harness` work no matter how pytest is invoked;
- keeps the checked-in fixture suites (fixtures/) OUT of this suite's own
  collection: they are inputs the runner tests execute in SUB-processes, and
  their test_*.py files must never be collected as tests of the harness.
"""
import sys
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

collect_ignore = ["fixtures"]
