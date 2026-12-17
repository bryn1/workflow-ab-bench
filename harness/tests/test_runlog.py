"""§Run-log schema gate: exact fields, and refusal of every planted-bad row."""
import copy

import pytest

from harness import runlog

VALID = {
    "run_id": "T07-armB-r1", "task_id": "T07", "task_type": "add", "arm": "B",
    "pilot": False,
    "ts_prompt": "2026-12-20T22:04:11Z", "ts_final": "2026-12-21T02:11:47Z",
    "model_ids": {"coder": "qwen4-35b-a3b|qwen3.8-flash-next",
                  "architect": "qwen3.8-flash-next"},
    "selection_log": [
        {"candidate": "C1", "model": "qwen4-35b-a3b", "disposition": "discarded"},
        {"candidate": "C2", "model": "qwen4-35b-a3b", "disposition": "integrated"},
    ],
    "serving_config_hash": "sha256:" + "a" * 64, "lane": "vm100+spark",
    "sampling": {"temp": 0.2, "top_p": 0.95},
    "repo_head": "9a9402f", "sealed_suite_hash": "sha256:" + "b" * 64,
    "fix_rounds": 1, "first_pass": False, "final_pass": True, "pass_rerun": None,
    "defects_first": 3, "tokens_total": 284300,
    "api_wall_seconds": {"vm100": 1180, "lane_e": 2010}, "queue_wait_seconds": 900,
    "orchestrator_seconds": 540, "human_minutes": 10,
    "t_first_candidate": 410, "t_first_pass": 13100, "t_final_pass": 14856,
    "candidate_file_diff": "4/6 distinct", "notes": "",
}


def test_protocol_example_row_is_valid_and_appends(tmp_path):
    path = tmp_path / "runlog.jsonl"
    runlog.append_row(path, copy.deepcopy(VALID))
    lines = path.read_text().splitlines()
    assert len(lines) == 1
    assert __import__("json").loads(lines[0])["run_id"] == "T07-armB-r1"


def _bad(mutate):
    row = copy.deepcopy(VALID)
    mutate(row)
    return row


@pytest.mark.parametrize("name,mutate", [
    ("arm-C", lambda r: r.update(arm="C")),
    ("task_type", lambda r: r.update(task_type="green")),
    ("extra-field", lambda r: r.update(something_extra=1)),
    ("missing-field", lambda r: r.pop("notes")),
    ("pilot-string", lambda r: r.update(pilot="false")),
    ("pass-with-rerun", lambda r: r.update(pass_rerun=1)),  # pass row must be null (F14)
    ("fail-without-rerun", lambda r: r.update(final_pass=False, pass_rerun=None)),
    ("fix-round-over-cap", lambda r: r.update(fix_rounds=3, final_pass=False, pass_rerun=0)),
    ("ts-reversed", lambda r: r.update(ts_prompt="2026-12-21T02:11:47Z",
                                       ts_final="2026-12-20T22:04:11Z")),
    ("bad-disposition", lambda r: r.update(selection_log=[
        {"candidate": "C1", "model": "m", "disposition": "merged"}])),
    ("tokens-string", lambda r: r.update(tokens_total="284300")),
    ("hash-scheme", lambda r: r.update(serving_config_hash="md5:" + "c" * 32)),
])
def test_planted_bad_rows_are_refused(name, mutate, tmp_path):
    path = tmp_path / "runlog.jsonl"
    with pytest.raises(runlog.RunlogSchemaError):
        runlog.append_row(path, _bad(mutate))
    assert not path.exists()  # refused rows never touch the file


def test_first_pass_implies_final_pass(tmp_path):
    with pytest.raises(runlog.RunlogSchemaError):
        runlog.validate(_bad(lambda r: r.update(first_pass=True, final_pass=False)))
