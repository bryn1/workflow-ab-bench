# DA-VERDICT-C3 — FINAL gate of RESEARCH-protocol-v4.md (MEASUREMENT PROTOCOL v4, MC 13487, cycle 3, final)

Adversarial re-gate by the `devils-advocate` profile (agent-7), 2026-12-16, FINAL cycle per gate brief.
Method: each c2 fix-item re-instrumented with a FRESH throwaway pytest suite under `.tmp/da-c3/`
(probe evidence: `.tmp/da-c3/probe-evidence.txt`), the producer's probe re-checked not trusted, then
stop-list honored (sign-test math, §External-evidence content, the 12 CLOSED c2 items, F1–F14 mechanics
— sampled for NEW regressions only). Verdict rule applied as given: FIX reserved for falsifiable
run-breaking / oracle-estimand-corrupting defects; bounded residue after three honest cycles is recorded
noted-noted.

## §Fix-item audit (rows 1–4)

| Fix-item | Status | Evidence (line-refs + instrument, this session) |
|----------|--------|--------------------------------------------------|
| 1. Report-mangle (closes F3/N-F1) | **CLOSED as contract; residual N-C3-1** | Coherent across all five sites re-read in full: B5 L55, §Oracle L76 (untruncated), §Scheduling phase-2 L165, T9 L124, T14 L129 — identical content-set {exit code, test IDs + status, one-line failure message (short expected/actual)} + `--tb=line -q`/`--tb=no` + `longrepr` strip, cross-referenced. Fresh instrument (`.tmp/da-c3/probe-evidence.txt`): default `-q` DOES echo the whole failing body (planted-bad side re-measured: 7 shared ≥10-char blocks incl. whole source lines); `--tb=line` echoes E-lines + `file:line` but no body; with a harness-mangled JSON report (contract content-set), shared WHOLE LINES with the sealed file = 0 and ≥10-char overlaps = test-function names inside permitted test IDs only. v4's own note "`--tb=line` alone still echoes an assertion-expression line, so the JSON strip is the operative half" — confirmed by measurement. Residual (the permitted message field can still carry source text) → N-C3-1. |
| 2. Harness-error class (closes N-F3) | **CLOSED** | Table re-checked against the INSTALLED pytest (9.0.3): `ExitCode` enum printed this session = {OK:0, TESTS_FAILED:1, INTERRUPTED:2, INTERNAL_ERROR:3, USAGE_ERROR:4, NO_TESTS_COLLECTED:5} — matches v4's 2/3/4/5 labels exactly. All six codes measured HERE (not accepted from producer): 0 (pass-only), 1 (assertion fail), 2 (collection error, no-conftest-interference), 3 (live INTERNALERROR via a broken plugin), 4 (`--no-such-flag`), 5 (no tests). ONE bounded re-run unambiguous: note lands in the affected run's run-row notes; `pass_rerun` explicitly excluded ("exists only for cap-FAILs"); sign-test rows untouched (final_pass still one verdict per run, harness-error never grades). Port namespace + timeout operative: §Scheduling L155–160 — harness assigns the per-run range; harness (the phase-2 runner, outside agent reach) enforces the kill and classifies. Residuals → N-C3-2, N-C3-3. |
| 3. T4↔T11 pinned-model criterion (closes N-F2) | **CLOSED** | T4 (L119), T11 (L126), F17 (L328) all state the same criterion: hash = pinned model-id + engine start args per leg; T4 invalidation on pinned-config change ONLY; foreign loaded-list churn (incl. `forseti-31b-it` eviction) = expected queue-wait event. `grep invalidat*` → exactly 3 hits, zero contradiction: a forseti swap that unloads `qwen4-35b-a3b` changes LOADED-STATE (T11 domain), not the pinned entry's config (T4 domain) — the two rows can no longer grade one event both ways. Residual (snapshot source unnamed) → N-C3-4. |
| 4. P3 polish rows (N-F4, N-F5) | **CLOSED** | (i) T13 L128 now reads "sealed files NEVER enter the agent-reachable sandbox — the harness executes them from harness-side storage" — harmonized with phase 1/2. (ii) §Run-log example `selection_log` lists ALL 6 candidates C1–C6 (L192–197), matching the "every candidate" mandate. (iii) §Reuse-first L135 states copy-and-extend once ("this bench's `harness/` is a copy of it, extended (not rewritten)"). |

## §New findings (this cycle)

| # | Sev | § ref | Defect (falsifiable) + measured basis |
|---|-----|-------|----------------------------------------|
| N-C3-1 | P2 | §Oracle seal sentence (L76), phase-2 (L165), T14 (L129) | The contract's PERMITTED "one-line failure message" can carry verbatim sealed-source text, and T14's green leg is not assertable as literally worded. Measured this session: (a) a failing assert WITH a custom message yields `reprcrash.message` first line = the custom string VERBATIM (`"sealed-invariant: the Swedish label must stay Månadsavgift"`, incl. quote char) — a conservative first-line, 120-char, `--tb=no` report still carried it; (b) at a realistic 300-char truncation the pytest where-chain carries `register_fee(amount=2500, tenant=` (37-char verbatim block, call signature + param values). Consequence: "no report written into the sandbox carries any of it" (§Oracle) is false for any implementation that passes pytest's message text through (the natural reading of "short expected/actual"); and "ZERO text overlap between sealed test file contents and any report" (T14) can never go green — permitted test IDs contain the test-function names, which ARE file content. NOT gate-classed: bounded (one line per failing test; suite authored from the public spec, so carried text ≈ spec restatement + parameter values), and it resolves at the protocol's own week-1 gate (T14 red+green evidence MUST be pasted before campaign — the author cannot produce a green without defining the instrument). Fix rides the harness-build brief, not the doc: (a) message generator = first crash line with `+ where` chains stripped (or fully harness-synthesized); (b) sealed-suite rule at freeze: NO custom assert-message strings (or declared public); (c) T14 instrument defined = shared whole non-trivial source lines OR ≥12-char shared substrings, EXCLUDING test-ID/status tokens — my probe demonstrates both sides of this exact instrument (red: naive report 7 blocks incl. whole lines; green: compliant report 0 lines / nodeid-names only). |
| N-C3-2 | P3 | §Oracle harness-error (L76) | ONE bounded re-run leaves an unowned edge: if the re-run ALSO lands harness-error, the run has no graded outcome and no rule assigns the pair's disposition (vm100-down owns wave-abort + owner-decision; nothing owns double transient). Suggest mirroring the vm100-down line (owner decision on the card) in the harness brief; rare behind port-namespace + fresh-venv + timeout. |
| N-C3-3 | P3 | §Oracle (L76) "exit 1 (assertion failures)" | Exit 1 mechanically covers in-test runtime errors (e.g., arm service not listening → ConnectionError, browser crash) graded as arm FAIL on the primary endpoint. Mostly-correct for service-down (that IS an arm failure); the thin non-arm sub-class (infra blip mid-suite) is unmitigated — recorded, bounded by the sandbox rules. |
| N-C3-4 | P3 | T4 (L119) | Hash scope is unambiguous (model-id + engine start args, per leg) but the SNAPSHOT SOURCE is unnamed: `/v1/models` exposes no engine args; the harness must read llama-swap's config/admin API on vm100 (ssh path `vm100`, user `a3090`, exists per the Q4 row [GIVEN]). Recommend the harness brief names: per-wave snapshot of the pinned llama-swap config entry (+ the :8888 launch args) → hash → `serving_config_hash` (field exists L198). |

## §Noted-noted (not gating, cost-of-business)

- Revision-log F3 row (L314) still narrates the v3-era wording "fixer sees ONLY failing test names + **pytest assertion output**" — superseded by F15; a run-day quick reader could take it live. Tag "(superseded by F15)" when the doc is next touched.
- T14 carries T13's "planted-bad proof per stack" wording, though the report-mangler is stack-agnostic — harmless over-satisfying.
- Timeout value and per-run port-range size unspecified — harness-author picks, trivially implementable (kill by the phase-2 runner).
- Planted-bad-patch author for F13 left unspecified — carried from c2, noted-not-gated there; fleet rule doesn't require it.

## §What I re-instrumented vs accepted (truth-audit rule)

Re-ran myself: full pytest exit-code matrix 0/1/2/3/4/5 on the installed pytest 9.0.3 + `ExitCode` enum
print; report-mangle leak/red-check matrix (body echo, E-line echo, compliant-mangle overlaps,
where-chain carry at 140/300 chars, verbatim custom-message carry, planted-bad red side) — evidence +
scratch in `.tmp/da-c3/probe-evidence.txt` (producer's `.tmp/pytest-probe-c3/` re-checked and confirmed).
Estimand lock: §Question, §Hypotheses, §Design+stats, §External-evidence re-diffed v3↔v4 — all BYTE-IDENTICAL
(the c2 promise that nothing moved there holds). v3 SUPERSEDED banner present (head). Owner fidelity:
all 12 quoted ruling fragments grep-compared v4↔evidence-C3 — 12/12 BOTH, incl. the "perhapes" typo and
both Q5 artifacts verbatim. Old-metric grep: `gpu_seconds_3090`/`lane_wall_seconds` only in retirement
rows (L90, L316). Accepted per stop-list/brief: §External-evidence fetch-quotes (producer-verified; USE
judged), bostadsratt public status [GIVEN], sign-test math (settled c1), the 12 CLOSED c2 items' mechanics.

## §Verdict rationale

RECONSIDER no: the protocol decides the owner's ratified bundle question as framed. FIX no: all four
c2 fix-items are CLOSED at mechanic level with my own instruments; no defect found this cycle is
run-breaking or estimand-corrupting — N-C3-1 is a bounded, spec-adjacent residual that the protocol's
own pre-campaign setup-evidence gate forces the harness author to resolve, and it is recorded here
(with the exact implementation rule and both red/green probe outputs) to ride the harness-build brief.
Estimand byte-stable, owner rulings verbatim, residual risks recorded (this file + AL-1) → executable
as written. SHIP.

# CONFIDENCE: 0.62
# JUDGED: 5348f39b4b8aac503808b533d3427f821594dcedea794122eda9b0e4f808f6d6
# VERDICT: SHIP
