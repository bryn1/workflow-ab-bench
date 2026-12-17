"""Wave-start engine snapshot (T4 + N-F2 scope, §Scheduling).

Writes runs/<wave>/engine-snapshot.json containing:
  * the llama-swap config dir listing with sha256 per file, captured by ONE
    ssh call to a3090@192.168.5.230 (a read-only `find | sha256sum`);
  * GET :8888 /v1/models for the Lane E name-binding check.

T4 invalidation compares the PINNED model's config hashes only — that is why
every config file is hashed individually and the raw `sha256sum` lines are
kept verbatim: foreign loaded-list churn is expected (T11), only the pinned
model's own config changing invalidates a day's runs. `pinned_hash` is the
T4 criterion helper.

ssh + HTTP are injectable (tests mock; unit tests never touch live hosts —
the campaign's ONE allowed live smoke is run by the operator).
"""
import hashlib
import json
import subprocess
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SSH_TARGET = "a3090@192.168.5.230"
SPARK_MODELS_URL = "http://192.168.5.223:8888/v1/models"

_LIST_CMD = "cd %s && find . -type f | sort | xargs -r sha256sum"


def _ssh(cmd_runner, target, config_dir):
    proc = cmd_runner(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                       target, _LIST_CMD % config_dir],
                      capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError("ssh listing failed (rc=%d): %s"
                           % (proc.returncode, proc.stderr[-400:]))
    return proc.stdout


def parse_sha256sum(text):
    """sha256sum output -> {relpath: sha256}; tolerates the './' prefix."""
    files = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) != 2 or len(parts[0]) != 64:
            continue
        rel = parts[1]
        if rel.startswith("./"):
            rel = rel[2:]
        files[rel] = parts[0]
    return files


def _http_json(url, fetcher):
    text = (fetcher or _default_fetch)(url)
    return json.loads(text)


def _default_fetch(url):
    with urllib.request.urlopen(url, timeout=10.0) as resp:
        return resp.read().decode("utf-8", "replace")


def pinned_hash(config_files, model_id):
    """T4/N-F2 criterion: sha256 over ONLY the config files whose path names
    the pinned model id (or its -/_ variants). Empty selection -> None (the
    caller must treat "pinned config not found" as an invalid snapshot)."""
    variants = (model_id, model_id.replace("-", "_"), model_id.replace("_", "-"))
    selected = sorted(sha for path, sha in config_files.items()
                      if any(v in path for v in variants))
    if not selected:
        return None
    return "sha256:" + hashlib.sha256("\n".join(selected).encode("utf-8")).hexdigest()


def build_snapshot(ssh_target, config_dir, spark_models_url, ssh_runner=None, fetcher=None):
    listing = parse_sha256sum(_ssh(ssh_runner or subprocess.run, ssh_target, config_dir))
    models = _http_json(spark_models_url, fetcher)
    return {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "llama_swap": {"ssh_target": ssh_target, "config_dir": config_dir,
                       "files": listing},
        "spark": {"url": spark_models_url, "models": models},
    }


def write_engine_snapshot(wave_dir, ssh_target=SSH_TARGET, config_dir=None,
                          spark_models_url=SPARK_MODELS_URL,
                          ssh_runner=None, fetcher=None):
    """Compose + persist runs/<wave>/engine-snapshot.json; returns the dict."""
    if not config_dir:
        raise ValueError("config_dir is required (llama-swap config dir on vm100)")
    snap = build_snapshot(ssh_target, config_dir, spark_models_url, ssh_runner, fetcher)
    out = Path(wave_dir) / "engine-snapshot.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snap, indent=1), encoding="utf-8")
    return snap
