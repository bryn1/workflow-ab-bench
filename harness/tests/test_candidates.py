"""Arm-B candidate generator — mocked endpoints only (no live GPU traffic).

Every gate here is proven to be able to go RED (the planted-bad cases are the
vm100-down exit-42, the INVALID candidate, the model-mismatch refusal and the
dead-lane wave abort — each asserts the FAILURE path, not just the happy one).
"""
import json
from pathlib import Path

import pytest

from harness.tools import candidates as C

VM_MODELS = {"data": [{"id": "forseti-31b-it", "status": {"value": "unloaded"}},
                     {"id": C.VM100_MODEL, "status": {"value": "loaded"}}]}
LANE_MODELS = {"data": [{"id": C.LANE_E_MODEL}]}

FILE_BLOCK = ("```python\nFILE: app/__init__.py\n\n```\n"
              "```python\nFILE: app/server.py\nprint('hi %s')\n```\n")
VM_TEXT = "my take:\n\n" + (FILE_BLOCK % "vm") + "\nThat's the service."
LANE_TEXT = "```FILE: main.py\nprint('lane')\n```\nprose tail"

VM_STATS_PRE = ('{"qwen4-35b-a3b": {"request_completed": 3, "tokens_evaluated": 100, '
                '"tokens_predicted": 20}}')
VM_STATS_POST = ('{"qwen4-35b-a3b": {"request_completed": 6, "tokens_evaluated": 400, '
                 '"tokens_predicted": 80}}')
PROM_PRE = ('vllm:prompt_tokens_total{model="Qwen3.8-Flash-Next"} 100\n'
            'vllm:completion_tokens_total{model="Qwen3.8-Flash-Next"} 10\n')
PROM_POST = ('vllm:prompt_tokens_total{model="Qwen3.8-Flash-Next"} 700\n'
             'vllm:completion_tokens_total{model="Qwen3.8-Flash-Next"} 90\n')


class FakeAPI:
    """Mock /v1/models + /v1/chat/completions; per-host fail and usage fields."""

    def __init__(self, vm_text=VM_TEXT, lane_text=LANE_TEXT, fail=None,
                 vm_models=VM_MODELS, lane_models=LANE_MODELS, usage=True):
        self.texts = {"8090": vm_text, "8888": lane_text}
        self.docs = {"8090": vm_models, "8888": lane_models}
        self.fails = {k: list(v) for k, v in (fail or {}).items()}  # host -> [attempt idx]
        self.usage = usage
        self.count = {"8090": 0, "8888": 0}
        self.gets = []

    def _host(self, url):
        return "8090" if "8090" in url else "8888"

    def get_json(self, url, timeout=None):
        self.gets.append(url)
        host = self._host(url)
        self.count[host] += 1
        if self.count[host] in self.fails.get(host, []):
            raise ConnectionError("simulated conn drop")
        return self.docs[host]

    def post_json(self, url, payload, timeout=None):
        host = self._host(url)
        self.count[host] += 1
        if self.count[host] in self.fails.get(host, []):
            raise ConnectionError("simulated conn drop")
        assert payload["model"] == (C.VM100_MODEL if host == "8090" else C.LANE_E_MODEL)
        body = {"id": "x", "choices": [{"message": {"role": "assistant",
                                                    "content": self.texts[host]}}]}
        if self.usage:
            body["usage"] = {"prompt_tokens": 500, "completion_tokens": 250,
                             "total_tokens": 750}
        return body


def make_usage_fetch():
    """Advancing meter: first fetch per endpoint group = pre, second = post."""
    state = {}

    def fetch(url):
        key = "lane" if "8888" in url else "vm"
        n = state.get(key, 0)
        state[key] = n + 1
        if key == "lane":
            return PROM_PRE if n % 2 == 0 else PROM_POST
        return VM_STATS_PRE if n % 2 == 0 else VM_STATS_POST
    return fetch


def no_sleep(_):
    pass


@pytest.fixture
def pkg(tmp_path):
    task = tmp_path / "tasks" / "T99"
    task.mkdir(parents=True)
    (task / "spec.md").write_text("SPEC-BODY: build the thing\n", encoding="utf-8")
    (task / "clarifications.md").write_text("CLAR-BODY: Q/A frozen\n", encoding="utf-8")
    sandbox = tmp_path / "sandbox" / "T99" / "armB"
    sandbox.mkdir(parents=True)
    return task, sandbox


def run_main(tmp_path, pkg, api, wave_id="w1", extra=()):
    task, sandbox = pkg
    wave = tmp_path / "runs" / wave_id
    code = C.main(["--task", str(task), "--sandbox", str(sandbox), "--wave-dir", str(wave),
                   "--wave-id", wave_id, *extra],
                  get_fn=api.get_json, post_fn=api.post_json,
                  usage_fetch_fn=make_usage_fetch(), sleep=no_sleep)
    return code, wave


# ---------------------------------------------------------------- extraction

def test_extract_multi_file_and_fence_info_variant():
    text = ("prose\n```python\nFILE: app/a.py\nline1\nline2\n```\nmid\n"
            "```FILE: b/c.txt\ndata\n```\n")
    files, skipped = C.extract_files(text)
    assert files == {"app/a.py": "line1\nline2", "b/c.txt": "data"}
    assert skipped == []


def test_extract_never_guesses_unsafe_paths():
    text = ("```\nFILE: /etc/passwd\nx\n```\n```\nFILE: ../esc.py\nx\n```\n"
            "```\nFILE: C:\\win\\x.py\nx\n```\n```\nFILE: ok.py\ny\n```\n")
    files, skipped = C.extract_files(text)
    assert files == {"ok.py": "y"}
    assert len(skipped) == 3  # each refused path is LISTED, never silently dropped


def test_extract_prose_yields_no_files_never_guessed():
    files, skipped = C.extract_files("Sure! I would structure it as app/server.py "
                                     "and use FastAPI. ```python\nprint(1)\n```")
    assert files == {} and skipped == []  # plain block without FILE: header -> ignored


def test_extract_duplicate_header_first_wins():
    text = "```\nFILE: a.py\none\n```\n```\nFILE: a.py\ntwo\n```"
    files, skipped = C.extract_files(text)
    assert files == {"a.py": "one"} and skipped == ["duplicate:a.py"]


def test_prompt_contains_spec_clarifications_and_contract():
    p = C.build_prompt("SPECX", "CLARX", "/tmp/sb")
    assert "SPECX" in p and "CLARX" in p and "/tmp/sb" in p
    assert "product decisions are yours" in p and "FILE:" in p


# ---------------------------------------------------------------- wave gen

def test_happy_wave_files_and_call_log(tmp_path, pkg):
    code, wave = run_main(tmp_path, pkg, FakeAPI())
    assert code == 0
    rows = [json.loads(l) for l in (wave / "calls.jsonl").read_text().splitlines()]
    assert len(rows) == 6
    for r in rows:  # pinned sampling params recorded on EVERY call row
        assert r["temperature"] == C.TEMPERATURE and r["top_p"] == C.TOP_P
        assert r["max_tokens"] == C.MAX_TOKENS and r["status"] == "ok"
    assert sum(1 for r in rows if r["group"] == "vm100") == 3
    assert sum(1 for r in rows if r["group"] == "lane_e") == 3
    raw0 = json.loads((wave / "cand-raw" / "0" / "response.json").read_text())
    assert raw0["usage_in_response"]["total_tokens"] == 750  # recorded raw
    assert (wave / "cand-raw" / "0" / "tree" / "app" / "server.py").exists()
    assert (wave / "cand-raw" / "3" / "tree" / "main.py").exists()
    assert "SPEC-BODY" in json.loads((wave / "prompt.json").read_text())["prompt"]


def test_usage_snapshots_delta_not_summed_with_response_usage(tmp_path, pkg):
    _, wave = run_main(tmp_path, pkg, FakeAPI())
    snaps = json.loads((wave / "usage-snapshots.json").read_text())
    d_vm = snaps["vm100"]["delta"]  # flattened dot-paths (usage.py idiom)
    assert d_vm["qwen4-35b-a3b.tokens_evaluated"] == 300.0
    assert d_vm["qwen4-35b-a3b.request_completed"] == 3.0
    assert snaps["lane_e"]["delta"]["vllm:prompt_tokens_total"] == 600.0
    # THE RULE: two sources recorded separately; the tool never emits a
    # combined counter — each group entry carries ONLY before/after/delta.
    assert all(set(g) <= {"before", "after", "delta", "snapshot_error"}
               for g in snaps.values())
    row0 = json.loads((wave / "calls.jsonl").read_text().splitlines()[0])
    assert "usage_in_response" not in row0  # per-call raw lives in response.json
    assert snaps["vm100"]["before"]["qwen4-35b-a3b.tokens_evaluated"] == 100.0


def test_dead_meter_recorded_not_faked(tmp_path, pkg):
    api = FakeAPI()
    lane_meter = make_usage_fetch()  # ONE instance: its counter must advance

    def dead_stats(url):
        if "8090" in url:
            raise ConnectionError("no /stats on this llama-swap build (404/witness)")
        return lane_meter(url)
    task, sandbox = pkg
    wave = tmp_path / "runs" / "w9"
    code = C.main(["--task", str(task), "--sandbox", str(sandbox), "--wave-dir", str(wave),
                   "--wave-id", "w9"], get_fn=api.get_json, post_fn=api.post_json,
                  usage_fetch_fn=dead_stats, sleep=no_sleep)
    assert code == 0
    snaps = json.loads((wave / "usage-snapshots.json").read_text())
    assert snaps["vm100"]["delta"] is None and "snapshot_error" in snaps["vm100"]
    assert snaps["lane_e"]["delta"]["vllm:completion_tokens_total"] == 80.0  # lane fine


def test_retry_once_then_ok(tmp_path, pkg):
    # host counter #1 = pre-probe GET; #2 = first vm100 chat call (then its retry)
    api = FakeAPI(fail={"8090": [2]})
    code, wave = run_main(tmp_path, pkg, api)
    assert code == 0
    rows = [json.loads(l) for l in (wave / "calls.jsonl").read_text().splitlines()]
    assert rows[0]["attempts"] == 2
    assert all(r["attempts"] == 1 for r in rows[1:])


def test_invalid_candidate_recorded(tmp_path, pkg):
    api = FakeAPI(lane_text="I cannot emit files, here is prose only.")
    code, wave = run_main(tmp_path, pkg, api)
    assert code == 0  # INVALID is a candidate outcome, not a harness error
    raw3 = json.loads((wave / "cand-raw" / "3" / "response.json").read_text())
    assert raw3["extraction"]["status"] == "INVALID" and raw3["extraction"]["files"] == []
    assert not (wave / "cand-raw" / "3" / "tree").exists()  # empty tree, never guessed
    rows = [json.loads(l) for l in (wave / "calls.jsonl").read_text().splitlines()]
    assert sum(1 for r in rows if r["status"] == "INVALID") == 3


def test_anonymization_deterministic_shuffle_and_log(tmp_path, pkg):
    _, wave_a = run_main(tmp_path, pkg, FakeAPI(), wave_id="seed-7")
    _, wave_b = run_main(tmp_path / "other", pkg, FakeAPI(), wave_id="seed-7")
    log_a = json.loads((wave_a / "anonymization.log").read_text())
    log_b = json.loads((wave_b / "anonymization.log").read_text())
    assert log_a["shuffle_raw_order"] == log_b["shuffle_raw_order"]  # seed = wave id
    assert log_a["seed"] == "seed-7"
    order = log_a["shuffle_raw_order"]
    assert sorted(order) == list(range(6))  # a permutation, exactly 6 slots
    assert order != list(range(6))  # actually SHUFFLED (identity order leaks GPU/order)
    for n in range(6):
        neutral = wave_a / ("cand-%d" % n)
        raw = wave_a / "cand-raw" / str(order[n]) / "tree"
        got = {str(p.relative_to(neutral)): p.read_text() for p in neutral.rglob("*") if p.is_file()}
        want = {str(p.relative_to(raw)): p.read_text() for p in raw.rglob("*") if p.is_file()} \
            if raw.exists() else {}
        assert got == want  # the neutral dir carries exactly its raw slot's tree
        assert log_a["map"]["cand-%d" % n]["raw_slot"] == order[n]
    tpl = log_a["selection_log_template"]  # F2 template, dispositions blank for B3
    assert [e["candidate"] for e in tpl] == ["cand-%d" % i for i in range(6)]
    assert all(e["disposition"] == "" and e["reason"] == "" for e in tpl)
    for e in tpl:  # template source_model matches the map (model per raw slot)
        model = C.VM100_MODEL if log_a["map"][e["candidate"]]["raw_slot"] < 3 else C.LANE_E_MODEL
        assert e["source_model"] == model


def test_invalid_candidate_still_gets_empty_neutral_dir(tmp_path, pkg):
    _, wave = run_main(tmp_path, pkg, FakeAPI(vm_text="just prose, no blocks at all"))
    empties = [d for d in wave.iterdir() if d.is_dir() and d.name.startswith("cand-")
               and not any(d.iterdir())]
    assert len(empties) == 3  # the three INVALID slots: neutral dirs exist, empty


# ---------------------------------------------------------------- aborts

def test_vm100_down_exits_42_never_silent_3(tmp_path, pkg, capsys):
    api = FakeAPI(fail={"8090": [1, 2]})  # probe + its one retry both die
    code, wave = run_main(tmp_path, pkg, api)
    assert code == 42
    assert "vm100-down rule" in capsys.readouterr().err
    assert json.loads((wave / "wave-abort.json").read_text())["reason"]
    assert not any(p.name.startswith("cand-") and p.is_dir() and p.name != "cand-raw"
                   for p in wave.iterdir())  # NO anonymized wave dirs on an abort
    assert api.count["8888"] == 0  # lane E never touched either: the wave just stops


def test_model_id_mismatch_loud_fail(tmp_path, pkg, capsys):
    api = FakeAPI(vm_models={"data": [{"id": "forseti-31b-it"}]})
    code, wave = run_main(tmp_path, pkg, api)
    assert code == 3
    err = capsys.readouterr().err
    assert "model-id mismatch" in err and C.VM100_MODEL in err
    assert (wave / "wave-abort.json").exists()


def test_lane_e_down_after_retry_loud_abort(tmp_path, pkg, capsys):
    # host counter #1 = pre-probe GET; #2,#3 = first lane chat call + its retry
    api = FakeAPI(fail={"8888": [2, 3]})
    code, wave = run_main(tmp_path, pkg, api)
    assert code == 3
    assert "lane E candidate call dead" in capsys.readouterr().err
    assert not any(p.name.startswith("cand-") and p.is_dir() and p.name != "cand-raw"
                   for p in wave.iterdir())


def test_null_content_is_invalid_not_wave_abort(tmp_path, pkg):
    # witnessed 2026-12-17: with thinking on, a budget eaten by reasoning
    # returns choices[0].message.content = null — that candidate is INVALID,
    # the wave itself must NOT abort.
    api = FakeAPI()
    orig = api.post_json

    def null_content(url, payload, timeout=None):
        body = orig(url, payload, timeout)
        body["choices"][0]["message"]["content"] = None
        return body
    api.post_json = null_content
    code, wave = run_main(tmp_path, pkg, api)
    assert code == 0
    rows = [json.loads(l) for l in (wave / "calls.jsonl").read_text().splitlines()]
    assert len(rows) == 6 and all(r["status"] == "INVALID" for r in rows)


def test_missing_task_files_loud(tmp_path, pkg, capsys):
    task, sandbox = pkg
    (task / "clarifications.md").unlink()
    wave = tmp_path / "runs" / "wx"
    api = FakeAPI()
    code = C.main(["--task", str(task), "--sandbox", str(sandbox), "--wave-dir", str(wave)],
                  get_fn=api.get_json, post_fn=api.post_json,
                  usage_fetch_fn=make_usage_fetch(), sleep=no_sleep)
    assert code == 3 and "task package unreadable" in capsys.readouterr().err


def test_extract_comment_dialect_header():
    """'# FILE: <path>' as first body line is the same contract (wave
    T01-B 2026-12-17: a candidate wrote the comment dialect; extraction is
    form-tolerant, path-guessing never)."""
    text = "```python\n# FILE: app/init.py\npass\n```\n```python\n  #FILE: b.py\nx\n```\n"
    files, skipped = C.extract_files(text)
    assert files == {"app/init.py": "pass", "b.py": "x"}
    assert skipped == []
