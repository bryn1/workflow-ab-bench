"""Sandbox prep: greenfield emptiness + bostadsratt deterministic export.

The real pinned clone lives in the bench-root sandbox/ dir (one level above
the repo); skipped only if that host path is absent. Read-only on the source
(git rev-parse + git archive); all writes land in tmp_path.
"""
from pathlib import Path

import pytest

from harness import sandbox_prep

BENCH_ROOT = Path(__file__).resolve().parents[3]  # .../workflow-ab-bench
SOURCE = BENCH_ROOT / "sandbox" / "bostadsratt-a"

needs_source = pytest.mark.skipif(
    not (SOURCE / ".git").exists(), reason="pinned ADD-target clone absent on this host")


def test_greenfield_creates_empty_dir(tmp_path):
    dest = sandbox_prep.prep_greenfield(tmp_path / "T02-armA-r1")
    assert dest.is_dir() and not any(dest.iterdir())


def test_greenfield_refuses_nonempty(tmp_path):
    dest = tmp_path / "used"
    dest.mkdir()
    (dest / "leftover").write_text("x")
    with pytest.raises(sandbox_prep.SandboxPrepError):
        sandbox_prep.prep_greenfield(dest)


@needs_source
def test_bostadsratt_two_exports_byte_equal_no_git(tmp_path):
    a = sandbox_prep.prep_bostadsratt(SOURCE, tmp_path / "a")
    b = sandbox_prep.prep_bostadsratt(SOURCE, tmp_path / "b")
    assert sandbox_prep.tree_digest(a) == sandbox_prep.tree_digest(b)
    assert not (a / ".git").exists()
    assert any(a.iterdir())  # a real tree, not an empty dir


@needs_source
def test_wrong_expected_head_refuses_export(tmp_path):
    with pytest.raises(sandbox_prep.SandboxPrepError):
        sandbox_prep.prep_bostadsratt(SOURCE, tmp_path / "x",
                                      expected_head="0000000")


def test_export_refuses_nonempty_dest(tmp_path):
    dest = tmp_path / "d"
    dest.mkdir()
    (dest / "junk").write_text("x")
    with pytest.raises(sandbox_prep.SandboxPrepError):
        sandbox_prep.prep_bostadsratt(SOURCE, dest)
