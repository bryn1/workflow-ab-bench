# Meter-shape witness — 2026-12-17 (MC 13498, first live witness for harness/usage.py)

One tiny generation call per endpoint ("reply with exactly: OK", max_tokens 16,
temperature 0.2, top_p 0.95), captured live. Recorded for the `usage.py` author
(the first live witness its docstring asked for) + the shapes the B2 generator
depends on.

## 1. Pinned model ids (both verified via /v1/models before coding)

| endpoint | /v1/models | state |
|---|---|---|
| vm100 llama-swap `http://192.168.5.230:8090` | ids: `forseti-31b-it`, `mellum2.1-12b`, `ornith-1.5-35b-a3b`, **`qwen4-35b-a3b`** | pinned model `status.value = "loaded"`; the foreign three `"unloaded"` (T11 swap partners) |
| Lane E `http://192.168.5.223:8888` | exactly one id: **`qwen3.8-flash-next`** (`root: nvidia/Qwen3.8-Flash-Next-NVFP4`, `max_model_len 262144`) | — |

## 2. llama-swap `/stats` SHAPE — THE HEADLINE FINDING

**There is NO `/stats` endpoint on this llama-swap build.** Probes (2026-12-17,
all from VM350):

| GET http://192.168.5.230:8090/… | result |
|---|---|
| `/stats` | **404** `text/plain` `404 page not found` |
| `/api/v1/stats` | 404 |
| `/api/v1/health` | 404 |
| `/api/v1/logs` | 404 |
| `/api/v1/events` | 404 |
| `/health` | **200** `text/plain` body `OK` |

Implication for `usage.py`: `VM100_STATS_URL` + `snapshot_json` can never yield
engine counters on this build. `tools/candidates.py` records the vm100 group's
before/after snapshots as `snapshot_error` (never a fake zero), so **the
response-body `usage` field is the only token-meter leg on vm100**. If an
engine-counter source is ever wanted on :8090, it must come from a newer
llama-swap exposing `/stats` (or equivalent) — until then `usage.py`'s vm100
path stays exercised only by mocks.

## 3. Raw usage fields of the witness calls (verbatim)

vm100 `qwen4-35b-a3b` (chat-completion, `usage` + llama.cpp `timings` ext):

```json
{
 "prompt_tokens": 27,
 "completion_tokens": 16,
 "total_tokens": 43,
 "prompt_tokens_details": {"cached_tokens": 0},
 "completion_tokens_details": {"reasoning_tokens": 16}
}
```

Lane E `qwen3.8-flash-next` (vLLM):

```json
{
 "prompt_tokens": 57,
 "total_tokens": 73,
 "completion_tokens": 16,
 "prompt_tokens_details": {"cached_tokens": 0, "created_cache_tokens": 0, "multimodal_tokens": null},
 "completion_tokens_details": {"reasoning_tokens": 16}
}
```

Both legs DO expose the OpenAI-style `usage` — §Metrics `tokens_total` is
computable per call from the response body on both hosts.

## 4. Live response shapes that changed the generator (both engines, same quirk)

Thinking is ON by default on BOTH engines: with the tiny 16-token budget the
whole reply went to reasoning — `finish_reason: "length"`, and
`choices[0].message.content` was `""` (llama.cpp: text under
`reasoning_content`) / `null` (vLLM: under `reasoning`). Consequences pinned
in `tools/candidates.py`: a null/empty `content` is a LIVE shape → that
candidate extracts to zero files → recorded **INVALID** (never a wave abort);
real candidate waves use the generous 16k `max_tokens`. llama.cpp also
returns a `timings` object (prompt/predicted ms, per-token rates) — kept raw
inside `cand-raw/<slot>/response.json`, recorded, never summed with `usage`.

## 5. Lane E `/metrics` sample (usage.py Prometheus leg, works as designed)

```
vllm:num_requests_running{engine="0",model_name="qwen3.8-flash-next"} 9.0
vllm:prompt_tokens_total{engine="0",model_name="qwen3.8-flash-next"} 6.103941761e+09
vllm:request_success_total{engine="0",finished_reason="stop",model_name="qwen3.8-flash-next"} 63811.0
vllm:request_success_total{engine="0",finished_reason="length",model_name="qwen3.8-flash-next"} 275.0
```

(712 lines total; `usage.parse_prometheus` sums label sets per metric name —
matches this exposition format. Note: shared fleet lane — the counters carry
ALL fleet traffic; only before/after DELTAS during a serialized group are
ours, per usage.py's serialization assumption.)
