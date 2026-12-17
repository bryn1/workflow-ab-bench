"""Fresh seed dirs per run (§Scheduling+sandbox sandbox rules).

greenfield : an empty directory — the task spec is built from scratch.
bostadsratt: a clean `git archive HEAD | tar -x` export of the pinned local
             clone (HEAD 9a9402f…), NO .git in the export, HEAD verified at
             prep time. git archive output is deterministic (tree-ordered,
             commit-time mtimes), so two exports are byte-equal; the test
             proves that and this module exposes `tree_digest` for the check.

Everything writes into a destination dir passed by the caller (the wave
runner passes sandbox/<task>/<arm>/); nothing here touches the source clone.
"""
import hashlib
import subprocess
from pathlib import Path

BOSTADSRATT_HEAD = "9a9402f"  # pinned ADD-target HEAD (§Arms parity rules)


class SandboxPrepError(Exception):
    pass


def prep_greenfield(dest):
    """Create an EMPTY seed dir; refuses a non-empty existing one."""
    dest = Path(dest)
    if dest.exists() and any(dest.iterdir()):
        raise SandboxPrepError("greenfield dest is not empty: %s" % dest)
    dest.mkdir(parents=True, exist_ok=True)
    return dest


def _git_head(source_repo, git):
    proc = git(["git", "-C", str(source_repo), "rev-parse", "HEAD"],
               capture_output=True, text=True)
    if proc.returncode != 0:
        raise SandboxPrepError("cannot read HEAD of %s: %s"
                               % (source_repo, proc.stderr[-400:]))
    return proc.stdout.strip()


def prep_bostadsratt(source_repo, dest, expected_head=BOSTADSRATT_HEAD, git=None):
    """Clean HEAD export into `dest`; verifies HEAD and absence of .git."""
    git = git or subprocess.run
    head = _git_head(source_repo, git)
    if not head.startswith(expected_head):
        raise SandboxPrepError(
            "ADD-target clone HEAD %s != pinned %s — refuse to export"
            % (head, expected_head))
    dest = Path(dest)
    if dest.exists() and any(dest.iterdir()):
        raise SandboxPrepError("export dest is not empty: %s" % dest)
    dest.mkdir(parents=True, exist_ok=True)
    archive = subprocess.run(["git", "-C", str(source_repo), "archive", "HEAD"],
                             capture_output=True)
    if archive.returncode != 0:
        raise SandboxPrepError("git archive failed: %s" % archive.stderr[-400:])
    tar = subprocess.run(["tar", "-x", "-C", str(dest)], input=archive.stdout)
    if tar.returncode != 0:
        raise SandboxPrepError("tar extraction failed (rc=%d)" % tar.returncode)
    if (dest / ".git").exists():
        raise SandboxPrepError("export carries .git — clean-export contract broken")
    return dest


def tree_digest(root):
    """sha256 over sorted relpaths + file bytes: the byte-equality witness."""
    root = Path(root)
    agg = hashlib.sha256()
    files = sorted(p for p in root.rglob("*") if p.is_file())
    for path in files:
        rel = path.relative_to(root).as_posix().encode("utf-8")
        agg.update(rel + b"\0")
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                agg.update(chunk)
        agg.update(b"\0")
    return agg.hexdigest()
