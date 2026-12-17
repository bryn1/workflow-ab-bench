"""Token-counter snapshots + per-run delta attribution (§Metrics, cost lines).

Two endpoints, two formats:
  * vm100 llama-swap (http://192.168.5.230:8090) — JSON per-model stats; every
    numeric field is captured (flattened dot-paths), whatever llama-swap
    exposes per model this release (counters such as completed/failed/swap,
    and token counters when present).
  * spark-a Lane E (http://192.168.5.223:8888) — Prometheus /metrics; every
    *_total counter is captured, label sets summed per metric name
    (prompt_tokens_total, completion_tokens_total, …).

SERIALIZATION ASSUMPTION (noted per brief): deltas are attributable to a run
only because runs serialize per stratum — one run touches one endpoint at a
time, so before/after snapshots bound exactly that run's traffic. If a future
wave ever overlaps two runs on the same endpoint, the delta is shared traffic
and must be discarded, not apportioned. Counters can also reset (engine
restart between snapshots): negative deltas are returned raw and must be read
as "counter reset mid-window", never silently clamped.

The fetcher is injectable (tests mock; no live GPU endpoint is hit in tests).
"""
import json
import re
import urllib.request

VM100_STATS_URL = "http://192.168.5.230:8090/stats"
SPARK_A_METRICS_URL = "http://192.168.5.223:8888/metrics"

_METRIC_LINE = re.compile(
    r"^(?P<name>[a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{[^}]*\})?\s+(?P<value>[-+0-9.eE]+)$")


def _fetch(url, timeout=10.0):
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def flatten_numeric(obj, prefix=""):
    """Recursive walk: every numeric leaf -> {dotted.path: float}."""
    out = {}
    if isinstance(obj, dict):
        for key, value in obj.items():
            path = "%s.%s" % (prefix, key) if prefix else str(key)
            if isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                out[path] = float(value)
            elif isinstance(value, (dict, list)):
                out.update(flatten_numeric(value, path))
    elif isinstance(obj, list):
        for idx, value in enumerate(obj):
            path = "%s[%d]" % (prefix, idx)
            if isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                out[path] = float(value)
            elif isinstance(value, (dict, list)):
                out.update(flatten_numeric(value, path))
    return out


def parse_prometheus(text):
    """Prometheus exposition text -> {metric_name: summed value} over label sets."""
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = _METRIC_LINE.match(line)
        if match:
            try:
                out[match.group("name")] = out.get(match.group("name"), 0.0) \
                    + float(match.group("value"))
            except ValueError:
                continue
    return out


def snapshot_json(url, fetcher=None):
    return flatten_numeric(json.loads((fetcher or _fetch)(url)))


def snapshot_prometheus(url, fetcher=None):
    return parse_prometheus((fetcher or _fetch)(url))


def capture(endpoints=None, fetcher=None):
    """One before/after snapshot pair input: {host: {counter: value}}."""
    endpoints = endpoints or {
        "vm100": ("json", VM100_STATS_URL),
        "spark_a": ("prometheus", SPARK_A_METRICS_URL),
    }
    snap = {}
    for host, (kind, url) in endpoints.items():
        snap[host] = (snapshot_json if kind == "json" else snapshot_prometheus)(url, fetcher)
    return snap


def delta(before, after):
    """Per-host counter deltas (after - before). New counters count from 0."""
    out = {}
    for host, after_host in after.items():
        before_host = before.get(host, {})
        keys = set(before_host) | set(after_host)
        moves = {key: after_host.get(key, 0.0) - before_host.get(key, 0.0) for key in keys}
        moves = {k: v for k, v in moves.items() if v != 0.0}
        if moves:
            out[host] = moves
    return out


def attribute_run(run_id, before, after):
    """The run's attributed counters: {run_id, hosts} — caller writes it into
    the run row's tokens_total / notes per the serialization assumption."""
    return {"run_id": run_id, "hosts": delta(before, after)}
