"""Measurement harness for the workflow-ab-bench A/B campaign (MC 13496).

Modules (one concern each):
    wfab_json_plugin  pytest plugin, loaded with -p from harness-side; writes the
                      RAW per-test JSON report under runs/<run_id>/private/.
    mangle            report-mangle contract + the T14 zero-overlap red-check.
    sealcheck         tests.lock verification (hashes as of the freeze commit).
    sandbox_prep      fresh seed dirs (greenfield empty / bostadsratt clean export).
    runner            one sealed-suite run: WFAB_* env, free port, exit-code-only
                      grading, harness-error class with ONE bounded re-run.
    usage             token-counter snapshots (llama-swap :8090 stats + spark-a
                      :8888 /metrics) and per-run delta attribution.
    engine_args       wave-start engine snapshot: ssh config listing + sha256,
                      spark /v1/models -> runs/<wave>/engine-snapshot.json.
    runlog            results/runlog.jsonl append with §Run-log schema validation.
    tools/candidates  Arm-B B2 wave generator: 3+3 coder calls (vm100 :8090 +
                      Lane E :8888), FILE:/PATH extraction, usage snapshots via
                      usage.py, N1 anonymization, vm100-down exit 42.

The harness MEASURES run boundaries only; arm pipelines are spawned by the
orchestrator outside this package. No secrets: the SYRSAN_DOOR_TOKEN posture is
pinned inside the sealed conftest itself (tests-sealed/T04/conftest.py), the
harness provides only WFAB_APP_DIR / WFAB_PORT / WFAB_DB.
"""
