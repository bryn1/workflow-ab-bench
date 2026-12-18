"""Arm-B candidate generator (protocol §Arms B2 + B3 mechanics N1/F2, MC 13498).

Per benchmark task: ONE coder prompt (spec + frozen clarifications + the
write-into-sandbox contract), 3 chat-completion requests to vm100 llama-swap
(model `qwen4-35b-a3b` @ :8090) + 3 to Lane E (model `qwen3.8-flash-next` @
:8888), pinned sampling params recorded on every call row (protocol parity
rule: identical temperature/top_p across arms — defaults are the protocol's
pinned example values, override only to re-pin the WHOLE campaign).

USAGE ACCOUNTING (the named rule): every call row records the OpenAI-style
`usage` field of the response body verbatim (`usage_in_response`), and
`harness.usage` engine-counter snapshots are taken before/after EACH endpoint
group (vm100 /stats JSON; :8888 /metrics Prometheus) with the delta stored in
usage-snapshots.json. The two are RECORDED, NEVER SUMMED TOGETHER — adding
response-usage onto the engine delta would double-count the same tokens; the
delta is the cross-check / fallback when a response carries no usage. The
current llama-swap build on vm100 has no /stats route (404, witnessed
2026-12-17): that snapshot records `snapshot_error` instead, honestly.

FILE EXTRACTION: the prompt demands one fenced block per file whose first
line is `FILE: <rel/path>` (a fence header ` ```FILE: <rel/path> ` is also
accepted). Zero extracted files -> the candidate is recorded INVALID with an
empty tree — paths are NEVER guessed silently. Unsafe paths (absolute, `..`,
drive letters, backslashes) are skipped and listed.

ANONYMIZATION (N1): raw slots 0..2 = vm100, 3..5 = lane_e; the trees are
copied to runs/<wave>/cand-0..5/ in a shuffled order (seed = wave id, logged)
and anonymization.log maps neutral-name -> (raw slot, model, order) plus the
F2 selection_log TEMPLATE (candidate/source_model/disposition/reason; the B3
child fills disposition/reason and NEVER reads this file — that is the point
of N1).

VM100-DOWN RULE (protocol §Arms, F2): if :8090 is unreachable (after the one
transport retry) the WHOLE wave aborts with exit code 42 — never a silent
3-candidate wave. A dead Lane E call after retry aborts loudly too (exit 3,
as any loud fail: model-id mismatch, missing task files). All HTTP/usage
fetchers are injectable (tests mock; unit tests never touch live endpoints).
"""
import argparse
import json
import random
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

try:
    from .. import usage
except ImportError:  # direct-script idiom (tools/t14_demo.py pattern)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from harness import usage

VM100_URL = "http://192.168.5.230:8090"
LANE_E_URL = "http://192.168.5.223:8888"
VM100_MODEL = "qwen4-35b-a3b"
LANE_E_MODEL = "qwen3.8-flash-next"
TEMPERATURE = 0.2      # pinned defaults (protocol §Run-log schema example);
TOP_P = 0.95           # re-pin per campaign via flags, never per arm.
MAX_TOKENS = 16000
TIMEOUT = 900.0
BACKOFF = 5.0
EXIT_LOUD = 3
EXIT_VM100_DOWN = 42

GROUPS = (
    {"group": "vm100", "base": VM100_URL, "model": VM100_MODEL, "slots": (0, 1, 2)},
    {"group": "lane_e", "base": LANE_E_URL, "model": LANE_E_MODEL, "slots": (3, 4, 5)},
)


class LoudFail(Exception):
    """Wave refuses to run (bad package, model-id mismatch, lane E dead)."""


class Vm100Down(Exception):
    """Protocol §Arms: :8090 unavailable for the wave -> abort, exit 42."""


# ---------------------------------------------------------------- transport

def get_json(url, timeout=TIMEOUT):
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def post_json(url, payload, timeout=TIMEOUT):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def _is_transport(exc):
    """Retry-once class (protocol T6): timeout / 5xx / conn / torn body."""
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code >= 500
    return isinstance(exc, (urllib.error.URLError, TimeoutError, ConnectionError,
                            OSError, json.JSONDecodeError))


def _fetch_models(get_fn, base, timeout, sleep, retries=1):
    """/v1/models with the one transport retry. Raises Vm100Down / LoudFail."""
    last = None
    for attempt in range(retries + 1):
        if attempt:
            sleep(BACKOFF)
        try:
            return get_fn(base + "/v1/models", timeout)
        except Exception as exc:  # noqa: BLE001 — classified right below
            if not _is_transport(exc):
                raise LoudFail("models probe %s failed (non-transport): %r" % (base, exc))
            last = exc
    raise Vm100Down("%s unreachable after retry: %r" % (base, last)) if "8090" in base \
        else LoudFail("%s unreachable after retry (lane E): %r" % (base, last))


def _check_model(doc, model, base):
    ids = {m.get("id") for m in (doc or {}).get("data", [])}
    if model not in ids:
        raise LoudFail("model-id mismatch at %s: %r not in served %s "
                       "(protocol T4 — wave refuses; re-pin or restore serving)"
                       % (base, model, sorted(i for i in ids if i)))
    return {m.get("id"): (m.get("status") or {}).get("value") for m in doc.get("data", [])}


# ---------------------------------------------------------------- extraction

_FILE_HEAD = re.compile(r"^FILE:\s*(\S.*?)\s*$", re.IGNORECASE)


def _safe_rel(head):
    """None unless head is a clean sandbox-relative path (never guessed)."""
    if not head or head.startswith(("/", "~")) or "\\" in head \
            or re.match(r"^[A-Za-z]:", head):
        return None
    parts = Path(head).parts
    if not parts or ".." in parts or any(p in ("", ".") for p in parts):
        return None
    return "/".join(parts)


def extract_files(text):
    """{rel/path: content} + [skipped headers] from fenced blocks carrying a
    FILE: header (first body line — plain or '# '-commented — or the fence
    info line). Prose -> no files.
    D2 (instrument fix 2026-12-18, post-A5): models split the contract block
    in two — `FILE: path` alone in one fence, code in the immediately
    following fence (witnessed live on T05-B slot 0/1: 28 KB of code
    discarded, file recorded empty). When a header-bearing block yields EMPTY
    content, the non-empty body of the immediately following fence (only
    whitespace between) is adopted as its content."""
    files, skipped = {}, []
    lines = (text or "").split("\n")
    blocks = []  # (head_or_None, content_lines)
    i = 0
    while i < len(lines):
        if not lines[i].strip().startswith("```"):
            i += 1
            continue
        info = lines[i].strip()[3:].strip()
        i += 1
        body = []
        while i < len(lines) and not lines[i].strip().startswith("```"):
            body.append(lines[i])
            i += 1
        i += 1  # closing fence (tolerate EOF without one)
        head, content = None, body
        m = _FILE_HEAD.match(info)
        if m:
            head = m.group(1)
        elif body:
            first = body[0].lstrip()
            if first.startswith("#"):
                first = first.lstrip("#").lstrip()  # comment dialect '# FILE: <path>'
            m = _FILE_HEAD.match(first)
            if m:
                head, content = m.group(1), body[1:]
        blocks.append((head, content))
    k = 0
    while k < len(blocks):
        head, content = blocks[k]
        k += 1
        if head is None:
            continue  # plain code/prose block: no path — never guess one
        if not content and k < len(blocks) and blocks[k][0] is None and blocks[k][1]:
            content = blocks[k][1]  # D2 adopt (next block had no header)
            k += 1
        rel = _safe_rel(head)
        if rel is None:
            skipped.append(head)
            continue
        if rel in files:
            skipped.append("duplicate:%s" % head)
            continue
        files[rel] = "\n".join(content)
    return files, skipped


def build_prompt(spec, clarifications, sandbox_dir):
    return (
        "Implement the following task COMPLETELY from scratch. Write the "
        "complete implementation into {sandbox}; product decisions are yours.\n\n"
        "== TASK SPEC ==\n{spec}\n\n== CLARIFICATIONS (frozen Q&A, binding) ==\n"
        "{clar}\n\nOutput contract (exact): for EVERY file you create emit one "
        "fenced code block whose FIRST line is `FILE: <relative/path>` (path "
        "relative to {sandbox}; no absolute paths, no `..`). Whole files only, "
        "one block per file, never truncated; other prose is fine but files "
        "not carried by a FILE: block are LOST."
    ).format(sandbox=str(sandbox_dir), spec=spec, clar=clarifications)


# ---------------------------------------------------------------- generation

def _one_call(group, prompt, params, post_fn, timeout, sleep):
    url = group["base"] + "/v1/chat/completions"
    payload = {"model": group["model"], "messages": [{"role": "user", "content": prompt}],
               "temperature": params["temperature"], "top_p": params["top_p"],
               "max_tokens": params["max_tokens"]}
    last = None
    for attempt in (1, 2):  # one transport retry (T6)
        if attempt == 2:
            sleep(BACKOFF)
        t0 = time.monotonic()
        try:
            resp = post_fn(url, payload, timeout)
            wall = round(time.monotonic() - t0, 3)
            return resp, {"attempts": attempt, "api_wall_seconds": wall}
        except Exception as exc:  # noqa: BLE001 — classified right below
            if not _is_transport(exc):
                raise LoudFail("non-transport API failure %s: %r" % (url, exc))
            last = exc
    # dead after the retry: never a silent short wave (protocol §Arms F2)
    if group["group"] == "vm100":
        raise Vm100Down("vm100 candidate call dead after retry: %r" % (last,))
    raise LoudFail("lane E candidate call dead after retry: %r" % (last,))


MAX_CONTINUATIONS = 2   # amendment A5 (owner ruling 2026-12-18, MC 13487):
# "max 32k tokens should not be a limit that makes the bench fail, even
# compaction may run" -> a finish_reason=length candidate gets up to
# MAX_CONTINUATIONS continuations (its own output re-fed as the assistant
# turn); still ONE logical one-shot generation, same sampling params.
CONTINUE_MSG = ("Your previous answer hit the output length limit. Continue the answer "
                "EXACTLY where it stopped: same format (===FILE=path=== blocks), do not "
                "repeat any text already emitted, no acknowledgements, no commentary.")
CONTINUE_MSG_EMPTY = ("Your previous attempt produced no answer text. Output the COMPLETE "
                      "answer now in the required ===FILE=path=== format.")


def _finish_of(resp):
    try:
        return resp["choices"][0].get("finish_reason")
    except (KeyError, IndexError, TypeError):
        return None


def _usage_sum(*uses):
    out = {}
    for u in uses:
        if not isinstance(u, dict):
            continue
        for k, v in u.items():
            out[k] = (out.get(k) or 0) + v if isinstance(v, (int, float)) else out.get(k, v)
    return out


def _one_call_compact(group, prompt, params, post_fn, timeout, sleep):
    """A5 compaction wrapper: continuation loop over _one_call (transport
    retry rules identical to the first segment; a dead continuation call fails
    loudly the same way)."""
    resp, meta = _one_call(group, prompt, params, post_fn, timeout, sleep)
    parts = [_content_of(resp)]
    fins = [_finish_of(resp)]
    uses = [resp.get("usage")]
    seg = 0
    url = group["base"] + "/v1/chat/completions"
    while fins[-1] == "length" and seg < MAX_CONTINUATIONS:
        seg += 1
        acc = "".join(parts)
        cont = CONTINUE_MSG_EMPTY if not acc.strip() else CONTINUE_MSG
        payload = {"model": group["model"],
                   "messages": [{"role": "user", "content": prompt},
                                {"role": "assistant", "content": acc},
                                {"role": "user", "content": cont}],
                   "temperature": params["temperature"], "top_p": params["top_p"],
                   "max_tokens": params["max_tokens"]}
        last = None
        cresp = None
        cattempts = 0
        t0 = time.monotonic()
        for attempt in (1, 2):
            cattempts = attempt
            if attempt == 2:
                sleep(BACKOFF)
            try:
                cresp = post_fn(url, payload, timeout)
                break
            except Exception as exc:  # noqa: BLE001
                if not _is_transport(exc):
                    raise LoudFail("non-transport API failure %s: %r" % (url, exc))
                last = exc
        meta["api_wall_seconds"] = round((meta.get("api_wall_seconds") or 0) +
                                         (time.monotonic() - t0), 3)
        if cresp is None:
            if group["group"] == "vm100":
                raise Vm100Down("vm100 continuation dead after retry: %r" % (last,))
            raise LoudFail("lane E continuation dead after retry: %r" % (last,))
        parts.append(_content_of(cresp))
        fins.append(_finish_of(cresp))
        uses.append(cresp.get("usage"))
        meta["attempts"] = meta.get("attempts", 1) + cattempts
    merged = dict(resp)
    if seg:
        merged["choices"] = [dict(resp["choices"][0],
                                  message={"role": "assistant", "content": "".join(parts)})]
        merged["usage"] = _usage_sum(*uses)
    meta["continuations"] = seg
    meta["finish_reasons"] = fins
    return merged, meta


def _content_of(resp):
    """choices present but content None/"" is a LIVE SHAPE (witness 2026-12-17:
    both engines think before answering; if the token budget is eaten by
    reasoning, message.content is null/empty) -> "" -> candidate extracts to
    zero files -> recorded INVALID. Only a response WITHOUT choices is a
    service failure (loud abort)."""
    try:
        msg = resp["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        raise LoudFail("malformed chat-completion response: %r" % (str(resp)[:200],))
    content = msg.get("content")
    return "" if content is None else content


def _capture(fetch_fn, kind, url, wave_key):
    """usage.py engine snapshot for ONE host; honest error on a dead meter."""
    try:
        return usage.capture(endpoints={wave_key: (kind, url)}, fetcher=fetch_fn)[wave_key]
    except Exception as exc:  # noqa: BLE001 — 404 meter (this llama-swap build)
        return None


def _group_usage(fetch_fn, kind, url, before):
    after = _capture(fetch_fn, kind, url, "h")
    # usage.delta omits a host whose counters did not MOVE: that is a real
    # zero-traffic delta, not an error — record it as {}.
    entry = {"before": before, "after": after,
             "delta": None if before is None or after is None
             else usage.delta({"h": before}, {"h": after}).get("h", {})}
    if before is None or after is None:
        entry["snapshot_error"] = "engine meter unreachable/absent (see witness note)"
    return entry


def _write_json(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def _abort_note(wave_dir, reason):
    _write_json(Path(wave_dir) / "wave-abort.json",
                {"reason": reason, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})


def generate(task_dir, sandbox_dir, wave_dir, wave_id, *,
             vm100_url=VM100_URL, lane_e_url=LANE_E_URL,
             temperature=TEMPERATURE, top_p=TOP_P, max_tokens=MAX_TOKENS,
             timeout=TIMEOUT, get_fn=get_json, post_fn=post_json,
             usage_fetch_fn=None, sleep=time.sleep, reuse_groups=()):
    """Run one B2 wave; returns the wave-summary dict. Raises LoudFail /
    Vm100Down (main maps to exit 3 / 42)."""
    task_dir, wave_dir = Path(task_dir), Path(wave_dir)
    try:
        spec = (task_dir / "spec.md").read_text(encoding="utf-8")
        clar = (task_dir / "clarifications.md").read_text(encoding="utf-8")
    except OSError as exc:
        raise LoudFail("task package unreadable: %r" % (exc,))
    reuse_groups = tuple(reuse_groups)
    groups = [dict(GROUPS[0], base=vm100_url), dict(GROUPS[1], base=lane_e_url)]
    prompt = build_prompt(spec, clar, sandbox_dir)
    _write_json(wave_dir / "prompt.json", {"prompt": prompt, "wave_id": wave_id})

    # probe BEFORE + AFTER every wave (T4/T11): served ids + loaded state
    probes = {}
    for g in groups:
        probes[g["group"]] = _check_model(_fetch_models(get_fn, g["base"], timeout, sleep),
                                          g["model"], g["base"])
    params = {"temperature": temperature, "top_p": top_p, "max_tokens": max_tokens,
              "timeout": timeout}
    call_rows, summaries, snapshots = [], [], {}
    for g in groups:
        meter = (g["base"] + "/stats", "json") if g["group"] == "vm100" \
            else (g["base"] + "/metrics", "prometheus")
        before = _capture(usage_fetch_fn, meter[1], meter[0], "h")
        for slot in g["slots"]:
            raw = wave_dir / "cand-raw" / str(slot)
            cached = raw / "response.json"
            if g["group"] in reuse_groups and cached.exists():
                # --reuse-group: completed calls stay; only extraction/anonymize re-run
                w = json.loads(cached.read_text(encoding="utf-8"))
                resp = w["response"]
                meta = {k: v for k, v in w.items() if k in
                        ("attempts", "api_wall_seconds")}
                print("REUSE %s slot %s (call not re-run)" % (g["group"], slot))
            else:
                resp, meta = _one_call_compact(g, prompt, params, post_fn, timeout, sleep)
            files, skipped = extract_files(_content_of(resp))
            tree_old = raw / "tree"
            if tree_old.exists():
                shutil.rmtree(tree_old)
            _write_json(raw / "response.json", {
                "group": g["group"], "model": g["model"], "slot": slot,
                "params": params, **meta,
                "usage_in_response": resp.get("usage"),  # recorded raw, see rule above
                "response": resp,
                "extraction": {"status": "ok" if files else "INVALID",
                               "files": sorted(files), "skipped": skipped}})
            tree = raw / "tree"
            for rel, content in files.items():
                out = tree / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(content, encoding="utf-8")
            row = {"slot": slot, "group": g["group"], "model": g["model"], **params, **meta,
                   "status": "ok" if files else "INVALID", "files": sorted(files)}
            call_rows.append(row)
            summaries.append({"slot": slot, "model": g["model"],
                              "status": row["status"], "files": sorted(files)})
        snapshots[g["group"]] = _group_usage(usage_fetch_fn, meter[1], meter[0], before)
    for g in groups:  # after-wave probe: swap/eviction = queue event (T11)
        _check_model(_fetch_models(get_fn, g["base"], timeout, sleep), g["model"], g["base"])

    # ANONYMIZATION (N1): seed = wave id (logged); B3 reads only cand-0..5 trees.
    order = list(range(6))
    random.Random(str(wave_id)).shuffle(order)  # order[neutral] = raw slot
    by_slot = {s["slot"]: s for s in summaries}
    mapping = {}
    for neutral in range(6):
        raw = by_slot[order[neutral]]
        src = wave_dir / "cand-raw" / str(order[neutral]) / "tree"
        dst = wave_dir / ("cand-%d" % neutral)
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst) if src.exists() else dst.mkdir(parents=True)
        mapping["cand-%d" % neutral] = {"raw_slot": order[neutral], "model": raw["model"],
                                        "order": order[neutral], "status": raw["status"]}
    _write_json(wave_dir / "anonymization.log", {
        "wave_id": wave_id, "seed": str(wave_id), "shuffle_raw_order": order,
        "map": mapping,
        "selection_log_template": [  # F2: the B3 child fills disposition/reason
            {"candidate": "cand-%d" % neutral, "source_model": mapping["cand-%d" % neutral]["model"],
             "disposition": "", "reason": ""} for neutral in range(6)]})
    with open(wave_dir / "calls.jsonl", "w", encoding="utf-8") as fh:
        for row in call_rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    _write_json(wave_dir / "usage-snapshots.json", snapshots)
    return {"wave_id": wave_id, "candidates": summaries, "usage": snapshots}


def main(argv=None, *, get_fn=get_json, post_fn=post_json, usage_fetch_fn=None,
         sleep=time.sleep):
    ap = argparse.ArgumentParser(prog="candidates", description=__doc__.splitlines()[0])
    ap.add_argument("--task", required=True, help="task package dir (spec.md + clarifications.md)")
    ap.add_argument("--sandbox", required=True, help="dir the coders are told to write into")
    ap.add_argument("--wave-dir", required=True, help="runs/<wave> output dir")
    ap.add_argument("--wave-id", default=None, help="anonymization seed (default: wave dir name)")
    ap.add_argument("--vm100-url", default=VM100_URL)
    ap.add_argument("--lane-e-url", default=LANE_E_URL)
    ap.add_argument("--temperature", type=float, default=TEMPERATURE)
    ap.add_argument("--top-p", type=float, default=TOP_P)
    ap.add_argument("--max-tokens", type=int, default=MAX_TOKENS)
    ap.add_argument("--timeout", type=float, default=TIMEOUT)
    ap.add_argument("--reuse-group", action="append", default=[],
                    choices=["vm100", "lane_e"],
                    help="skip API calls of an already-completed group; re-extract from disk")
    a = ap.parse_args(argv)
    wave_dir = Path(a.wave_dir)
    wave_id = a.wave_id or wave_dir.resolve().name
    try:
        generate(a.task, a.sandbox, wave_dir, wave_id, vm100_url=a.vm100_url,
                 lane_e_url=a.lane_e_url, temperature=a.temperature, top_p=a.top_p,
                 max_tokens=a.max_tokens, timeout=a.timeout, get_fn=get_fn,
                 post_fn=post_fn, usage_fetch_fn=usage_fetch_fn, sleep=sleep,
                 reuse_groups=a.reuse_group)
    except Vm100Down as exc:  # protocol wave-abort signal (owner decides on the card)
        _abort_note(wave_dir, str(exc))
        print("WAVE ABORT (vm100-down rule, exit 42): %s" % exc, file=sys.stderr)
        return EXIT_VM100_DOWN
    except LoudFail as exc:
        _abort_note(wave_dir, str(exc))
        print("WAVE ABORT (exit %d): %s" % (EXIT_LOUD, exc), file=sys.stderr)
        return EXIT_LOUD
    print("wave %s: 6 candidates generated" % wave_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
