"""Usage snapshot math — mocked endpoints only (no live GPU traffic in tests)."""
from harness import usage

PROM = """# HELP vllm:prompt_tokens_total number of prefill tokens processed.
vllm:prompt_tokens_total{model="Qwen3.8-Flash-Next"} 1200.0
vllm:prompt_tokens_total{model="other"} 800.0
vllm:completion_tokens_total{model="Qwen3.8-Flash-Next"} 345.0
vllm:num_requests_running{} 2
garbage line ignored{
"""


def test_prometheus_parse_sums_label_sets_and_skips_junk():
    snap = usage.parse_prometheus(PROM)
    assert snap["vllm:prompt_tokens_total"] == 2000.0
    assert snap["vllm:completion_tokens_total"] == 345.0
    assert snap["vllm:num_requests_running"] == 2.0


def test_llama_swap_json_flattens_numeric_leaves():
    stats = {"qwen4-35b-a3b": {"request_completed": 10, "queue": {"position": 0},
                               "swaps": [1, 2], "loaded": True}}
    flat = usage.flatten_numeric(stats)
    assert flat["qwen4-35b-a3b.request_completed"] == 10
    assert flat["qwen4-35b-a3b.queue.position"] == 0
    assert flat["qwen4-35b-a3b.swaps[1]"] == 2
    assert "qwen4-35b-a3b.loaded" not in flat  # bools are not counters


def test_capture_dispatches_by_kind():
    def fake_fetch(url):
        if url.endswith("/metrics"):
            return PROM
        return '{"m": {"tokens": 5}}'
    snap = usage.capture(fetcher=fake_fetch)
    assert snap["spark_a"]["vllm:prompt_tokens_total"] == 2000.0
    assert snap["vm100"]["m.tokens"] == 5.0


def test_delta_math_new_reset_and_unchanged():
    before = {"spark_a": {"a_total": 10.0, "same_total": 4.0, "reset_total": 90.0}}
    after = {"spark_a": {"a_total": 25.0, "same_total": 4.0, "reset_total": 3.0,
                         "new_total": 7.0}}
    d = usage.delta(before, after)
    assert d["spark_a"]["a_total"] == 15.0      # attributed growth
    assert "same_total" not in d["spark_a"]      # unchanged: omitted
    assert d["spark_a"]["new_total"] == 7.0      # new counter counts from 0
    assert d["spark_a"]["reset_total"] == -87.0  # reset stays visible, never clamped


def test_attribute_run_shape():
    res = usage.attribute_run("R1", {"vm100": {"x": 1.0}}, {"vm100": {"x": 6.0}})
    assert res == {"run_id": "R1", "hosts": {"vm100": {"x": 5.0}}}
