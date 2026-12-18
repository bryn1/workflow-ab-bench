"""A5 compaction (owner ruling 2026-12-18): finish_reason=length candidates get
up to MAX_CONTINUATIONS continuations, re-fed with their own output. These
tests mock post_fn; no live endpoints. RED-PROOF: against pre-A5 code the
continuations key simply does not exist -> KeyError (gate can go red)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import candidates as C  # noqa: E402

GROUP = {"group": "vm100", "model": "m", "base": "http://x", "slots": [0]}
PARAMS = {"temperature": 0.2, "top_p": 0.95, "max_tokens": 32000, "timeout": 5}


def _resp(fr, content, usage=None):
    r = {"choices": [{"finish_reason": fr, "message": {"content": content}}]}
    if usage:
        r["usage"] = usage
    return r


def test_continuation_merges_across_truncation():
    calls = []

    def post(url, payload, timeout):
        calls.append(payload)
        if len(calls) == 1:
            return _resp("length", '```FILE: a.py\nprint("ha')
        return _resp("stop", 'llo\n```\n', {"prompt_tokens": 10, "completion_tokens": 5})

    resp, meta = C._one_call_compact(GROUP, "PROMPT", PARAMS, post, 5, lambda s: None)
    assert meta["continuations"] == 1
    assert meta["finish_reasons"] == ["length", "stop"]
    files, _ = C.extract_files(C._content_of(resp))
    assert files == {"a.py": 'print("hallo'}
    assert resp["usage"] == {"prompt_tokens": 10, "completion_tokens": 5}
    # continuation call carries the model's own partial as assistant turn
    msgs = calls[1]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[1]["content"].endswith('print("ha')


def test_null_content_continues_from_scratch():
    calls = []

    def post(url, payload, timeout):
        calls.append(payload)
        if len(calls) == 1:
            return _resp("length", None)  # reasoning ate the whole budget
        return _resp("stop", "```FILE: b.py\nx=1\n```")

    resp, meta = C._one_call_compact(GROUP, "PROMPT", PARAMS, post, 5, lambda s: None)
    assert meta["continuations"] == 1
    assert calls[1]["messages"][2]["content"].startswith("Your previous attempt")
    assert C.extract_files(C._content_of(resp))[0] == {"b.py": "x=1"}


def test_continuation_capped_and_clean_path_untouched():
    def always_len(url, payload, timeout):
        return _resp("length", "junk")

    resp, meta = C._one_call_compact(GROUP, "PROMPT", PARAMS, always_len, 5,
                                     lambda s: None)
    assert meta["continuations"] == C.MAX_CONTINUATIONS  # cap respected
    assert len(meta["finish_reasons"]) == C.MAX_CONTINUATIONS + 1

    n = [0]

    def clean(url, payload, timeout):
        n[0] += 1
        return _resp("stop", "```FILE: c.py\nz=1\n```")

    resp, meta = C._one_call_compact(GROUP, "PROMPT", PARAMS, clean, 5, lambda s: None)
    assert meta["continuations"] == 0 and n[0] == 1
    assert C.extract_files(C._content_of(resp))[0] == {"c.py": "z=1"}
