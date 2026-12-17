"""tests.lock verification: mismatch refuses the run (§Oracle)."""
import hashlib

import pytest

from harness import sealcheck

SHA_A = hashlib.sha256(b"alpha").hexdigest()
SHA_B = hashlib.sha256(b"beta").hexdigest()
LOCK_TEXT = "T01/%s  conftest.py\nT01/%s  test_x.py\n" % (SHA_A, SHA_B)


def test_parse_lock_roundtrip():
    entries = sealcheck.parse_lock(LOCK_TEXT)
    assert entries == {("T01", "conftest.py"): SHA_A, ("T01", "test_x.py"): SHA_B}


def test_parse_lock_rejects_malformed():
    with pytest.raises(ValueError):
        sealcheck.parse_lock("garbage line without the two-space shape")


def _suite(tmp_path, files):
    d = tmp_path / "tests-sealed" / "T01"
    d.mkdir(parents=True)
    for name, body in files.items():
        (d / name).write_text(body)
    return d


def test_verify_ok_when_hashes_match(tmp_path):
    d = _suite(tmp_path, {"conftest.py": "alpha", "test_x.py": "beta"})
    assert sealcheck.verify("T01", d, sealcheck.parse_lock(LOCK_TEXT)) == {
        "conftest.py": SHA_A, "test_x.py": SHA_B}


def test_tampered_file_refused(tmp_path):
    d = _suite(tmp_path, {"conftest.py": "TAMPERED", "test_x.py": "beta"})
    with pytest.raises(sealcheck.SealMismatch):
        sealcheck.verify("T01", d, sealcheck.parse_lock(LOCK_TEXT))


def test_extra_local_file_refused(tmp_path):
    d = _suite(tmp_path, {"conftest.py": "alpha", "test_x.py": "beta",
                          "test_extra.py": "sneaky"})
    with pytest.raises(sealcheck.SealMismatch):
        sealcheck.verify("T01", d, sealcheck.parse_lock(LOCK_TEXT))


def test_missing_locked_file_refused(tmp_path):
    d = _suite(tmp_path, {"conftest.py": "alpha"})
    with pytest.raises(sealcheck.SealMismatch):
        sealcheck.verify("T01", d, sealcheck.parse_lock(LOCK_TEXT))


def test_read_lock_from_git_history_not_head(tmp_path):
    calls = []

    def fake_git(argv, **kw):
        calls.append(argv)

        class P:
            returncode, stdout, stderr = 0, LOCK_TEXT, ""
        return P()

    entries = sealcheck.read_lock(tmp_path, freeze_sha="f" * 40, git=fake_git)
    assert calls[0][:3] == ["git", "-C", str(tmp_path)]
    assert "tests.lock" in calls[0][-1] and ("f" * 40) in calls[0][-1]
    assert entries[("T01", "conftest.py")] == SHA_A
