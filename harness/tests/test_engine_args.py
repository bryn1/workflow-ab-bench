"""Engine-args snapshotter with ssh + HTTP injected — no live host in tests."""
import json

import pytest

from harness import engine_args

CFG = {
    "model-qwen4-35b-a3b.yaml": "a" * 64,
    "model-forseti-31b-it.yaml": "b" * 64,
    "global.yaml": "c" * 64,
}
SHA_TEXT = "".join("%s  ./%s\n" % (sha, name) for name, sha in sorted(CFG.items()))
MODELS_JSON = {"object": "list",
               "data": [{"id": "Qwen3.8-Flash-Next", "object": "model"}]}


def fake_ssh_ok(cmd, **kw):
    class P:
        returncode, stdout, stderr = 0, SHA_TEXT, ""
    return P()


def fake_ssh_fail(cmd, **kw):
    class P:
        returncode, stdout, stderr = 255, "", "ssh: connect refused"
    return P()


def fake_fetch(url):
    return json.dumps(MODELS_JSON)


def test_snapshot_written_with_listing_and_models(tmp_path):
    snap = engine_args.write_engine_snapshot(
        tmp_path / "wave1", config_dir="/home/a3090/llama-swap/config",
        ssh_runner=fake_ssh_ok, fetcher=fake_fetch)
    out = tmp_path / "wave1" / "engine-snapshot.json"
    assert out.exists()
    on_disk = json.loads(out.read_text())
    assert on_disk == snap
    assert on_disk["llama_swap"]["files"] == {
        "model-qwen4-35b-a3b.yaml": CFG["model-qwen4-35b-a3b.yaml"],
        "model-forseti-31b-it.yaml": CFG["model-forseti-31b-it.yaml"],
        "global.yaml": CFG["global.yaml"]}
    assert on_disk["spark"]["models"]["data"][0]["id"] == "Qwen3.8-Flash-Next"
    assert on_disk["ts"].endswith("Z")


def test_pinned_hash_scopes_to_pinned_model_only_T4_T11():
    files = dict(CFG, **{"model-ornith-1.5-35b-a3b.yaml": "d" * 64})
    h1 = engine_args.pinned_hash(files, "qwen4-35b-a3b")
    # foreign llama-swap churn (new/changed OTHER models) must not move it
    files2 = dict(files, **{"model-forseti-31b-it.yaml": "e" * 64})
    assert engine_args.pinned_hash(files2, "qwen4-35b-a3b") == h1
    # the pinned model's own config change MUST move it (T4 invalidation trigger)
    files3 = dict(files, **{"model-qwen4-35b-a3b.yaml": "f" * 64})
    assert engine_args.pinned_hash(files3, "qwen4-35b-a3b") != h1


def test_pinned_hash_none_when_pinned_config_absent():
    assert engine_args.pinned_hash({"global.yaml": "c" * 64}, "qwen4-35b-a3b") is None


def test_ssh_failure_raises(tmp_path):
    with pytest.raises(RuntimeError):
        engine_args.write_engine_snapshot(tmp_path / "w", config_dir="/x",
                                          ssh_runner=fake_ssh_fail, fetcher=fake_fetch)


def test_config_dir_required(tmp_path):
    with pytest.raises(ValueError):
        engine_args.write_engine_snapshot(tmp_path / "w", ssh_runner=fake_ssh_ok,
                                          fetcher=fake_fetch)


def test_sha256sum_junk_lines_ignored():
    parsed = engine_args.parse_sha256sum("deadbeef x\n" + "9" * 64 + "  ./ok.yaml\n\n")
    assert parsed == {"ok.yaml": "9" * 64}
