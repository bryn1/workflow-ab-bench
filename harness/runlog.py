"""results/runlog.jsonl append with §Run-log schema validation (exact fields).

One JSONL row per arm-run. `validate` is the gate: exact key set (missing OR
extra keys are refused), per-field types/enums, and the example-row semantics
(F14): first_pass implies final_pass; a pass row carries pass_rerun null; a
FAIL row carries 0/1 (re-runs exist only for cap-reached FAILs); ts_final >=
ts_prompt. A refused row NEVER touches the file — the runlog only ever holds
schema-valid rows.
"""
import json
from datetime import datetime

FIELDS = (
    "run_id", "task_id", "task_type", "arm", "pilot",
    "ts_prompt", "ts_final",
    "model_ids", "selection_log", "serving_config_hash", "lane", "sampling",
    "repo_head", "sealed_suite_hash", "fix_rounds",
    "first_pass", "final_pass", "pass_rerun", "defects_first",
    "tokens_total", "api_wall_seconds", "queue_wait_seconds",
    "orchestrator_seconds", "human_minutes",
    "t_first_candidate", "t_first_pass", "t_final_pass",
    "candidate_file_diff", "notes",
)

DISPOSITIONS = {"integrated", "discarded"}


class RunlogSchemaError(Exception):
    """A row violating §Run-log schema: refused, never appended."""


def _req(cond, msg):
    if not cond:
        raise RunlogSchemaError(msg)


def _is_num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _ts(value, field):
    _req(isinstance(value, str) and value.endswith("Z"), "%s must be RFC3339 UTC (…Z)" % field)
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        raise RunlogSchemaError("%s is not a parseable RFC3339 instant: %r" % (field, value))


def validate(row):
    """Return the row unchanged when valid; raise RunlogSchemaError otherwise."""
    _req(isinstance(row, dict), "row must be a dict")
    keys = set(row)
    missing = set(FIELDS) - keys
    extra = keys - set(FIELDS)
    _req(not missing, "missing fields: %s" % sorted(missing))
    _req(not extra, "extra fields outside schema: %s" % sorted(extra))

    _req(isinstance(row["run_id"], str) and row["run_id"], "run_id must be non-empty")
    _req(isinstance(row["task_id"], str) and row["task_id"], "task_id must be non-empty")
    _req(row["task_type"] in ("greenfield", "add"), "task_type must be greenfield|add")
    _req(row["arm"] in ("A", "B"), "arm must be A|B")
    _req(isinstance(row["pilot"], bool), "pilot must be bool")

    ts_prompt = _ts(row["ts_prompt"], "ts_prompt")
    ts_final = _ts(row["ts_final"], "ts_final")
    _req(ts_final >= ts_prompt, "ts_final precedes ts_prompt")

    _req(isinstance(row["model_ids"], dict)
         and all(isinstance(k, str) and isinstance(v, str)
                 for k, v in row["model_ids"].items()),
         "model_ids must map str->str")
    _req(isinstance(row["selection_log"], list), "selection_log must be a list")
    for entry in row["selection_log"]:
        _req(isinstance(entry, dict) and set(entry) == {"candidate", "model", "disposition"}
             and all(isinstance(entry[k], str) and entry[k] for k in entry)
             and entry["disposition"] in DISPOSITIONS,
             "selection_log entry malformed (candidate/model/disposition required, "
             "disposition in %s): %r" % (sorted(DISPOSITIONS), entry))
    for field in ("serving_config_hash", "sealed_suite_hash"):
        _req(isinstance(row[field], str) and row[field].startswith("sha256:")
             and len(row[field]) == len("sha256:") + 64, "%s must be sha256:<64 hex>" % field)
    _req(isinstance(row["lane"], str) and row["lane"], "lane must be non-empty")
    sampling = row["sampling"]
    _req(isinstance(sampling, dict) and set(sampling) == {"temp", "top_p"}
         and all(_is_num(sampling[k]) for k in sampling),
         "sampling must be {temp, top_p} numeric")
    _req(isinstance(row["repo_head"], str) and row["repo_head"], "repo_head must be non-empty")
    _req(isinstance(row["fix_rounds"], int) and not isinstance(row["fix_rounds"], bool)
         and 0 <= row["fix_rounds"] <= 2, "fix_rounds must be int 0..2 (fix-cap 2)")

    _req(isinstance(row["first_pass"], bool) and isinstance(row["final_pass"], bool),
         "first_pass/final_pass must be bool")
    _req(not row["first_pass"] or row["final_pass"], "first_pass implies final_pass")
    _req(row["pass_rerun"] in (0, 1, None), "pass_rerun must be 0|1|null")
    if row["final_pass"]:
        _req(row["pass_rerun"] is None, "pass_rerun must be null on a pass row (F14)")
    else:
        _req(row["pass_rerun"] in (0, 1), "FAIL row must carry pass_rerun 0/1 (cap-FAIL re-run)")

    _req(isinstance(row["defects_first"], int) and not isinstance(row["defects_first"], bool)
         and row["defects_first"] >= 0, "defects_first must be int >= 0")
    for field in ("tokens_total", "queue_wait_seconds", "orchestrator_seconds", "human_minutes"):
        _req(_is_num(row[field]), "%s must be numeric" % field)
    _req(isinstance(row["api_wall_seconds"], dict)
         and all(isinstance(k, str) and _is_num(v)
                 for k, v in row["api_wall_seconds"].items()),
         "api_wall_seconds must map host->number")
    for field in ("t_first_candidate", "t_first_pass", "t_final_pass"):
        _req(row[field] is None or _is_num(row[field]), "%s must be number|null" % field)
    _req(isinstance(row["candidate_file_diff"], str), "candidate_file_diff must be str")
    _req(isinstance(row["notes"], str), "notes must be str")
    return row


def append_row(path, row):
    """Validate then append one JSONL row; invalid rows are refused unwritten."""
    validate(row)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row
