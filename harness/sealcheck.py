"""tests.lock verification before any sealed-suite run (§Oracle).

`tests.lock` lines: "<task_id>/<sha256-of-file>  <filename>" (two spaces).
The lock of record is read from the repo's GIT HISTORY at the recorded freeze
commit (`git show <freeze-SHA>:tests.lock`), never mutable HEAD (§Oracle);
`read_lock` takes the freeze SHA for exactly that. The runner re-computes
SHA-256 over the LOCAL sealed files and refuses the run on any mismatch.
Read-only git plumbing only — this module never writes to the repo.
"""
import hashlib
import subprocess


class SealMismatch(Exception):
    """Local sealed files disagree with tests.lock: run refused."""


def parse_lock(text):
    """tests.lock text -> {(task_id, filename): sha256}."""
    entries = {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        digest_part, _, name = line.partition("  ")
        task_id, _, digest = digest_part.partition("/")
        if not (task_id and digest and name and len(digest) == 64):
            raise ValueError("malformed tests.lock line: %r" % (line,))
        entries[(task_id, name.strip())] = digest
    return entries


def read_lock(repo_dir, freeze_sha=None, git=None):
    """Lock as of the freeze commit (git history); freeze_sha None = worktree copy."""
    git = git or subprocess.run
    if freeze_sha:
        proc = git(["git", "-C", str(repo_dir), "show", "%s:tests.lock" % freeze_sha],
                   capture_output=True, text=True)
        if proc.returncode != 0:
            raise SealMismatch("cannot read tests.lock at %s: %s"
                               % (freeze_sha, proc.stderr[-400:]))
        return parse_lock(proc.stdout)
    with open(str(repo_dir) + "/tests.lock", encoding="utf-8") as fh:
        return parse_lock(fh.read())


def hash_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def local_hashes(task_id, suite_dir):
    """{filename: sha256} for every .py file in the (flat) sealed suite dir."""
    import os
    out = {}
    for name in sorted(os.listdir(str(suite_dir))):
        path = os.path.join(str(suite_dir), name)
        if os.path.isfile(path) and name.endswith(".py"):
            out[name] = hash_file(path)
    return out


def verify(task_id, suite_dir, lock):
    """Compare local suite to the lock. Returns the file->sha map on success;
    raises SealMismatch on ANY mismatch or missing/unexpected file."""
    local = local_hashes(task_id, suite_dir)
    expected = {name: sha for (tid, name), sha in lock.items() if tid == task_id}
    problems = []
    for name, sha in sorted(expected.items()):
        if name not in local:
            problems.append("%s: locked file missing locally" % name)
        elif local[name] != sha:
            problems.append("%s: local %s != lock %s" % (name, local[name][:12], sha[:12]))
    for name in sorted(local):
        if name not in expected:
            problems.append("%s: local file not in lock" % name)
    if problems:
        raise SealMismatch("sealed suite %s fails hash verification: %s"
                           % (task_id, "; ".join(problems)))
    return local
