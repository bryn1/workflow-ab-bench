# MEASUREMENT PROTOCOL v4 — plan-first vs code-first workflow A/B (owner task 2026-12-16)

v4 by the `research` profile for MC card 13487 (FIX cycle 3 — final), applying EXACTLY the §Fix list for v4 of
the devils-advocate cycle-2 verdict (DA-verdict-c2.md items 1–4; its 12 CLOSED F-fixes are settled and
untouched; the cycle-1 mapping F1–F14 is carried in §Revision-log) and the owner's Q5 ratification recorded
verbatim in evidence-C3-owner-decisions.md. The estimand (the owner's Arm-B bundle as ratified) and all
owner-ruling wording are UNCHANGED. Supersedes RESEARCH-protocol-v3.md (SUPERSEDED banner prepended there per
versioned-truth). Part 1 = cited external evidence
(§External-evidence) — carried forward from v2 **verbatim** (byte-identical re-copy; not re-fetched, not
re-verified, not reworded; byte-identity v3↔v4 re-diffed at v4 authoring); Part 2 = paired A/B design for OUR
fleet (all other sections). Status: v4 — awaiting DA gate (cycle 3, final). Kept as one file: one protocol, one
subject; the cycle-3 DoD caps it at ~390 lines. Every external claim is tagged per citation-discipline; fleet facts are VERIFIED or [GIVEN] (verbatim
from the dispatch brief + owner rulings).

## §Question

Testable restatement: on a fixed corpus of frozen tasks (greenfield services + additions to an existing
repo), evaluated by sealed acceptance tests written blind to both arms, does Arm A (clarify→plan→architect→
DA-gate→single coder→tests→fix-loop) achieve a higher per-task sealed-suite pass rate than Arm B
(clarify→6 parallel coders on two GPU hosts→post-code analysis/architecture-decision/refactor→tests→fix-loop),
at acceptable extra cost (tokens + api_wall_seconds + queue_wait_seconds — F5), for our fleet's two serving
stacks (qwen3.8-flash-next on Lane E spark-a :8888, and the 35B-A3B MoE `qwen4-35b-a3b` on vm100's RTX 3090
served by llama-swap at http://192.168.5.230:8090 — pinned per Q4; loaded-state VERIFIED by probe
2026-12-16)? Secondary: does the answer differ by task type (greenfield vs add-to-large-repo)?

## §Hypotheses H0/H1

- **H0 (no difference):** for each paired task, sealed-suite reliability (final pass under fix-cap 2) does not differ between arms; any cost/speed differences are reported but do not rescue the hypothesis if reliability drops.
- **H1a (owner's hypothesis — restated per DA-F1, estimand unchanged):** Arm B's **bundle** reliability is non-inferior to Arm A, and Arm B's planning-phase cost/time saving is real. **Adoption clause:** an Arm-B win licenses replacing the current workflow with the OWNER'S BUNDLE exactly as specified in §Arms Arm B — code-first + fixed 6 = 3+3 dual-host candidates + post-code architect/refactor — costs included (6× coder compute, vm100 3090 dependency). A B-win does NOT license the general claim "planning before code is not a necessary step": the bundle confounds (no pre-plan) + (6-candidate compute) + (post-code architect), and causal mediation (did the plan itself cause A's wins?) needs a within-arm ablation = a second experiment (§Not-recommended).
- **H1b (counter, fleet prior work):** Arm A reliability > Arm B on tasks with hidden statement-order / cross-module logic (the VS-comp A/B pattern, §External-evidence E6) — the pipeline's intermediate gates catch defects a post-hoc review of 6 candidates misses.
The protocol is written to decide H0 vs {H1a,H1b}, NOT to prove the owner right.

## §Arms

**Arm A — status quo (baseline, exactly the current workflow — evidence-C3 item 4 ruling; single coder):**

| # | Step | Actor/model | Output artifact |
|---|------|-------------|-----------------|
| A1 | Clarify (frozen Q&A text, identical for both arms) | orchestrator | clarifications.md |
| A2 | Plan | plan profile (qwen3.8-flash-next, Lane E) | plan doc |
| A3 | Architect/design | design profile (flash-next) | architecture doc |
| A4 | Devils-advocate gate on the plan (SHIP required to proceed; 1 re-plan cycle max) | devils-advocate profile | DA verdict |
| A5 | Code (single coder, full access to A2–A4 docs + pinned repo HEAD) | code profile (flash-next) | patch/tree |
| A6 | Sealed tests run | harness | pytest result |
| A7 | Fix-loop, capped 2 rounds, re-sealed tests after each | code profile | patch + results |

**Arm B — proposed (code-first, architecture decided after code) — this bundle IS the estimand (F1):**

| # | Step | Actor/model | Output artifact |
|---|------|-------------|-----------------|
| B1 | Clarify (SAME frozen Q&A as A1) | orchestrator | clarifications.md (byte-identical) |
| B2 | 6 parallel coder candidates (count fixed 6 = 3+3 per Q5 — both verbatim artifacts in §Open-owner-decisions), same prompt, NO plan/arch docs: 3 via vm100 llama-swap API (model-id `qwen4-35b-a3b` @ :8090, pinned Q4), 3 via Lane E flash-next (lane-load/lane-watch rules) | coder children | 6 candidate trees |
| B3 | Candidate analysis + selection/integration + refactor — architecture decision made HERE by plan/design-profile child AFTER seeing code; candidate identity (GPU, order) anonymized from this child (mechanics N1: the harness copies candidate trees into neutral dirs and strips order/GPU markers BEFORE B3 reads them; the strip is logged in `runs/<run_id>/anonymization.log`). **Selection MUST log every candidate's source model + disposition (integrated/discarded) — `selection_log`, F2** | design profile (flash-next) | integrated tree + rationale + selection_log |
| B4 | Sealed tests run | harness | pytest result |
| B5 | Fix-loop, capped 2 rounds (identical cap as A7), fixer = flash-next; fixer sees ONLY its own tree + the harness-written report, which under the **report-mangle contract** carries ONLY {pytest exit code, test IDs + status, one-line failure message (short expected/actual)} — NEVER the sealed test source, and no pytest assertion output/traceback (§Oracle, §Scheduling lifecycle, T9, T14; F3/N-F1) | code profile | patch + results |

Parity rules: same task text, same clarifications, same sealed suite, same repo HEAD commit, same pinned
sampling params (temperature/top_p recorded and identical across arms), same fix-cap, same effort setting
(low, per fleet default). Arm A's coder sees the plan/arch; Arm B's B3 child sees candidate code — that is
the manipulation itself, everything else held.

**vm100-down rule (F2):** the treatment IS the ratified 3+3 bundle. If vm100 is unavailable for a wave, the
affected Arm-B runs are NOT silently downgraded to 3 flash-next candidates (that would be a different
treatment): the wave aborts, the gap is logged, and the OWNER decides (recorded on MC card 13487) whether to
resume 3+3 later or accept the deviation as a logged off-protocol record.

## §Task corpus

- Two types, paired across arms: **GREENFIELD** (small stdlib/FastAPI service specified from scratch — e.g. "expiry-URL shortener with rate limit + admin stats CLI"; "household chore-rotation planner with fair-scheduling API") and **ADD** (target RESOLVED by Q1: bryn1/bostadsratt, FastAPI+SQLite+vanilla SPA [GIVEN]; example: recurring monthly-fee registration + bank CSV import + auto-reconciliation vs tenant ledgers + Swedish matched/unmatched payments view). ADD target = bryn1/bostadsratt only; alternates dropped per Q1.
- Scale [RESOLVED Q2: "Pilot 4 tasks, then scale to 6+6 paired (Recommended)"]: pilot 4 tasks (2 GREENFIELD + 2 ADD) to shake the harness — excluded from inference — then **6+6 = 12 paired tasks (24 arm-runs)**, within the hard 1-month cap (Q8; may end early).
- **Frozen-before-runs rule [UPDATED per Q3 — "sealed tests published post-campaign"]:** task SPECS + clarifications are public in the repo from the freeze; SEALED TEST FILES are held in the local sandbox only, their CONTENTS withheld from the public repo until the campaign ENDS, then pushed. "Frozen" means: hash-pinned at a local freeze commit AND recorded in the repo via `tests.lock` (hashes public, contents withheld) — verification mechanics in §Oracle. **Freeze proof (F8, per MC 11509 D2):** the freeze is operative only when (a) the corpus+`tests.lock` commit is PUSHED to the public repo bryn1/workflow-ab-bench AND (b) the freeze commit SHA is appended to MC card 13487's append-only trail — both outside producer-only reach (local files are producer-reachable; a public push and a board trail are not). The fleet's ONE ratified spec-immutability mechanism (sealed-tests list + admission gate + knut seal, MC 11509 D2) is the product-repo route; a throwaway research bench sits outside its placement scope (executable-acceptance scope cap, MC 11509 D3), so it is recorded here considered-and-not-routed rather than silently bypassed; branch protection and a separate specs-repo stay REJECTED per D2 — not re-proposed. The freeze commit SHA is additionally recorded in results/. No task text or test changes after the freeze (additions require a new version of the corpus for future runs, never mid-campaign edits). Tasks authored by a `test`-profile child from owner-supplied intent, blind to arms.
- Tasks must be machine-checkable via pytest + API checks + rendered-UI checks (Playwright) with no human judgment in the pass/fail path.

## §Oracle

1. **Primary (deterministic):** sealed acceptance tests per task, authored by a `test`-profile child from  the spec ONLY (never shown either arm's output). Files live ONLY in the local sandbox `tests-sealed/<task>/`  (harness-side storage, withheld from the public repo per Q3 until campaign end). At the local freeze commit  the harness computes SHA-256 of every test file and commits `tests.lock` (task → file → SHA-256) to the  public repo at the freeze commit. **Pre-run hash verification without the repo carrying contents:** the  harness re-computes SHA-256 over the LOCAL sealed files and compares against the `tests.lock` **as of the  recorded freeze commit** (`git show <freeze-SHA>:tests.lock`, read from the repo's git history, not mutable  HEAD) plus the local freeze-commit manifest; any mismatch → run refused. Pass/fail = pytest exit code +  JSON report (FAIL_TO_PASS/PASS_TO_PASS style split where the spec defines pre-existing behavior), grading the arms ONLY on  exit 0 (green) and exit 1 (assertion failures).  **Harness-error class for suite runs (N-F3):** non-assertion outcomes — pytest exit 2 (collection error/interrupted), 3 (internal error), 4 (usage error), 5 (no tests collected), or an exceeded per-test-run timeout (§Scheduling sandbox rules) — classify as **harness-error**: exactly ONE bounded re-run with backoff, logged in the run row's notes, mirroring T6, and NEVER an arm fail (a harness-error re-run is not `pass_rerun`, which exists only for cap-FAILs, §Metrics). Exit-code semantics instrumented by the DA [TESTED — DA c2 demo, out/.tmp/pytest-demo/] and re-probed for v4 with a throwaway suite: 0/1/2/4/5 measured, 3 documented in the installed pytest `ExitCode` enum (`.tmp/pytest-probe-c3/probe-evidence.txt`, this dir).  **Measured with the source sealed (F3/N-F1):** both `first_pass` and `final_pass` are computed from  harness-generated pytest reports produced under the sealed-oracle mount lifecycle (§Scheduling+sandbox,  phases 1–3) and bounded by the **report-mangle contract** (§Scheduling phase 2: the sandbox-facing report carries ONLY {pytest exit code, test IDs + status, one-line failure message (short expected/actual)} — `--tb=line -q`/`--tb=no` with `longrepr`/traceback stripped from the JSON; red-check T14); no agent child in either arm ever holds the sealed test source, and no report written into the sandbox carries any of it.  **E2 discipline as absorbed (F13):** independent authorship, plus two new legs before freeze —  (a) **screening leg:** each suite is reviewed by a fresh `test`-profile reviewer child (not the author)  against the spec, asking "could this suite stay green while the implementation is broken?", findings  resolved pre-freeze (single-reviewer screening is the fleet-budget equivalent of E2's per-sample  professional-annotator campaign; the residual gap is stated, not hidden); (b) **planted-red leg** (fleet  rule: a gate that never went red is not a gate): every sealed suite MUST FAIL against one planted-bad  reference patch (a deliberately broken implementation) before the freeze; the red pytest output is pasted  into the freeze evidence file; a suite that stays green is rewritten and re-planted. Solve-rate ceiling  below 100% is expected and honest.
2. **Secondary (scored, never gates):** blind adversarial-reviewer rubric — architecture quality,  maintainability, defect count — on **anonymized final trees** (arm artifacts stripped, random letters  assigned, both arms of a pair presented side by side). Judge = qwen3.8-flash-next, anonymized side-by-side  pairs — RESOLVED Q6 (owner: "flash-next, anonymized side-by-side pairs (Recommended)"). SAME-FAMILY caveat  stays, honestly worded (T7): the fleet retro (E7) found same-family LLM judging a defect — therefore the  rubric is secondary only and never gates; the programmatic sealed suite remains the deciding oracle, and  the same-family caveat is reported alongside every rubric number.

## §Metrics

**Reliability** (primary endpoint = final pass per pair; all values land in the run-log; BOTH endpoints are
measured with the sealed source out of agent reach, F3):
- `first_pass` ∈ {0,1}: sealed suite green on A6/B4 with zero fix rounds. Formula: Σfirst_pass / n. Capture: pytest exit code.
- `final_pass` ∈ {0,1}: green within fix-cap 2. Capture: same.
- `defects_first`: count of failed sealed tests on the first run (pytest count from JSON report).
- `pass_rerun` ∈ {0,1,null} (renamed per F10; v2's name for this metric was misnamed): every run that reaches the fix-cap as FAIL gets exactly one re-run (identical params, recorded); `pass_rerun` = 1 if that re-run turns green, null for runs that did not reach cap-FAIL. Per-arm aggregate: FAIL→green flip rate = stochasticity record. This is re-run CONSISTENCY, not E7's pass^k (ALL k independent runs succeed, n≥5 per cell) — that leg is not met at this budget and is stated as §Accepted-limitations AL-1.

**Cost** (secondary; the konstant retro E7 requires token accounting, which the old bench lacked):
- `tokens_total = Σ(prompt_tokens + completion_tokens)` over ALL LLM calls of the run (planning, coding, fixers, selectors), read from the OpenAI-compatible `usage` field of each response — both :8888 and the vm100 server expose usage. Harness proxy logs every call line verbatim. This stays the ONLY cleanly attributable cost line (F5).
- `api_wall_seconds` (per host leg: `vm100` / `lane_e`): sum of CLIENT-observed per-call latencies (request sent → response fully consumed) over the run's API calls. Replaces v2's `gpu_seconds_3090` and `lane_wall_seconds`, which are DROPPED as per-run metrics (F5): under continuous batching and co-tenants (Lane E serves two DeepSWE campaigns + the whole fleet; the 3090 additionally hosts the DeepSWE strata engine and image-gen) no server-side span or 5 s nvidia-smi sampler attributes shared GPU time to our run. `api_wall_seconds` is attributable to OUR calls but duration-contaminated by co-execution — stated plainly.
- `queue_wait_seconds`: client-observed queue time before generation starts (llama-swap queue / Lane E lane-load), reported separately from work time.
- **Host utilization is CONTEXT, not a metric (F5):** the harness snapshots host state per wave (GPU utilization %, lane running/16) into `results/host-context.jsonl` — context for reading `api_wall_seconds`, never attributed to any run.
- `orchestrator_seconds` (seat/child time): sum of phase spans in the run-log.
- `human_minutes`: per Q8 (owner: "orchestrestrator notes, you confirm weekly") — the orchestrator logs one-line intervention rows per event; the owner confirms the tally weekly; owner's own minutes are not separately self-logged.

**Speed:**
- `t_first_candidate` = ts(B2 first candidate done) − ts(prompt); N/A for Arm A (reported as an Arm B property only).
- `t_first_pass` = ts(first green sealed run) − ts(prompt start).
- `t_final_pass` = ts(final green sealed run, or cap-reached FAIL) − ts(prompt start).
Capture: UTC timestamps written by the harness at every phase boundary; wall-clock only, never model latency as proxy.

## §Design+stats

- **Unit of comparison = the task pair.** Both arms run the identical task text + clarifications + sealed suite; order of arm execution alternates per task (counterbalancing), runs never concurrent on the same repo sandbox.
- **Primary test: paired sign test** on final_pass per pair (ties: both-pass or both-fail contribute to n but not to the discordant split; report discordants explicitly). Per task-type (n=6) AND combined (n=12), exact binomial (Clopper-Pearson CI) — no asymptotics at this n.
- **Honest small-n math:** at n=6 a two-sided sign test needs **6/6 discordant** for p=0.031 (5/6 → p=0.219); at combined n=12 it needs **≥10/12 discordant** for p<0.05 (9/12 → p≈0.15). Therefore the PRIMARY readout is the effect size (pairs won, with exact CI), and "no significant difference" is reported as *underpowered-to-detect*, never as equivalence. Non-gate metrics (defects, tokens, time) reported as paired medians + direction counts, no p-values manufactured.
- **Tie-premise caveat (F11):** the "6/6" and "≥10/12" thresholds above presume a ZERO-tie run — the sign test's denominator is the discordant count D, and ties shrink it: at D=8 all 8/8 are needed for p=0.0078 (7/8 → p=0.070; DA re-computation, accepted), and at ~50/50 pass rates expected D≈6 of 12. The effect-size-first readout and underpowered-to-detect wording above are exactly what carry this caveat.
- **Per-model attribution (F2) — reported, never gated:** the estimand stays the owner's ratified bundle. The harness additionally reports (a) per-model candidate survival — integrated-vs-discarded counts per source model, read off `selection_log`; and (b) a per-model subset analysis: do tasks where flash-next candidates survived differ from tasks where only 35B candidates survived (final_pass direction per subset, descriptive counts only, no p-values manufactured — cells are small). This is attribution DATA beside the bundle verdict, so a B-loss is never silently blamed on code-first alone.
- Pilot 4 tasks are harness shakedown only; excluded from every statistic.
- Re-runs: every cap-reached FAIL gets exactly one re-run (variance record, `pass_rerun`); no selective re-running.

## §Threats-to-validity table

| # | Threat | Mitigation (operative, not aspirational) |
|---|--------|------------------------------------------|
| T1 | Oracle captured by an arm | Test child authors from spec only, never shown arm outputs; suite hash-pinned at freeze commit BEFORE first run; hash re-checked per run. T1 covers oracle TAMPERING; oracle READING is closed by T13 (mount lifecycle) |
| T2 | Task-selection bias | Task specs + clarifications public in the repo from the freeze commit (Q3); sealed-test CONTENTS withheld locally until campaign end, hashes public via `tests.lock`; freeze SHA recorded; no mid-campaign edits; pilot excluded from inference |
| T3 | Judge/candidate-selection bias toward an arm | Candidate identities (GPU, order) hidden from B3 selector; rubric judge sees anonymized trees with arm identity stripped; selection must cite test-relevant reasons; `selection_log` recorded after selection (F2) |
| T4 | Model/version drift | Pin model-id `qwen4-35b-a3b` (:8090, Q4) + `qwen3.8-flash-next` (:8888) and serving-config hash per run (**N2 scope per N-F2: SHA-256 over the PINNED model's config only — model-id + engine start args, per leg — NOT the llama-swap loaded-models list**); probe `/v1/models` before AND after every wave; **T4 invalidation triggers on a pinned-model config change only** — then the affected day's runs are invalidated (re-run or quarantine); foreign llama-swap loaded-list churn (`forseti-31b-it`, `mellum2.1-12b`, `ornith-1.5-35b-a3b` swaps/evictions) is an EXPECTED queue-wait event (T11), never a day-invalidator — this pinned-model scope is the T4↔T11 criterion |
| T5 | Public-repo contamination (bostadsratt is public — models may have seen it) | ADD tasks specify features ABSENT from upstream history — **operative at freeze (F12): for each ADD spec, `git grep` its feature terms against the pinned bostadsratt HEAD; the zero-hit output is pasted into the freeze evidence file** (absence claimed only with the named instrument, citation-discipline); sealed tests exercise only new behavior; paired design on identical HEAD absorbs bias-in-difficulty; note residual, unmeasurable |
| T6 | GPU/lane contention — CAN BREAK calls, not just slow them | Contention can break calls, not only shift timing: fleet record MC#509.14 — a colliding run's contention made most calls instant-fail and destroyed the A/B arm's first verdict [FLEET-RECORD, kb row bd477fcb…, VERIFIED via kb_recall 2026-12-16]. Operative mitigations: transport-level failures (timeout/5xx/conn) classify as harness-error, retried ONCE with backoff; a candidate still dead after the retry is RE-SPAWNED (allowance logged in the run row's notes) and never counted as an arm fail; wall-time fields split queue vs work (`queue_wait_seconds` vs `api_wall_seconds`, F5); reliability analysis stays timing-blind. Lane E is SHARED with the two DeepSWE bench sessions under current fleet rules (Q7; v1's "benches KEEP PRIORITY / abort in-flight" is SUPERSEDED) — lane-load pre-flight GO/HOLD, running+N≤16, lane-watch on HOLD; on the 3090 llama-swap queue only, no priority claim, swaps count as queue-wait (T11) |
| T7 | Same-family judge (flash-next judging qwen-family output) | Owner ruled flash-next + anonymized side-by-side (Q6); primary oracle is programmatic (family-neutral) and decides; rubric secondary + anonymized + never gates; the E7 same-family defect is reported as a caveat with every rubric number |
| T8 | Arm B degenerates to "6 copies of one idea" (sampling noise ≠ diversity) | Record candidate pairwise diff (file-level) in run-log; report effective diversity; 3+3 dual-host split is itself a diversity lever |
| T9 | Fix-loop asymmetry | Identical cap (2) and identical fixer model both arms; the fixer sees ONLY its own tree + the harness report under the report-mangle contract — {pytest exit code, test IDs + status, one-line failure message (short expected/actual)}, produced per §Scheduling phase 2 (pytest `--tb=line -q` or `--tb=no`, `longrepr`/traceback text stripped from the JSON) — NEVER the sealed test source and no assertion output/traceback, in either arm (F3/N-F1; red-check T14); `first_pass` AND `final_pass` are both measured with the source sealed (§Oracle, §Scheduling phases 1–3) |
| T10 | Single-run stochasticity (lane samples) | Pinned identical temperature/top_p both arms; one re-run per cap-FAIL (`pass_rerun`, F10); E7's pass^k leg NOT met at this budget — §Accepted-limitations AL-1 |
| T11 | Foreign llama-swap eviction on vm100: :8090 also hosts `forseti-31b-it` (swedish-proofreading seats, ttl600 swap) and `mellum2.1-12b` (probe 2026-12-16 additionally lists `ornith-1.5-35b-a3b`) — a foreign swap can evict `qwen4-35b-a3b` mid-campaign | Harness probes llama-swap `/v1/models` loaded-state BEFORE and AFTER every 3090 wave; swap/eviction time is recorded as queue-wait (never arm time); foreign loaded-list churn is an EXPECTED queue-wait event — per the T4↔T11 criterion (N-F2), T4 invalidation triggers only on a change to the PINNED model's own config (model-id + engine args), never on loaded-list churn |
| T12 | Model confound inside Arm B (3/6 candidates from `qwen4-35b-a3b`; Arm A's coder is flash-next-only) — a B-loss cannot be attributed to code-first alone | Estimand stays the ratified bundle (F1 adoption clause); `selection_log` attributes every surviving candidate's source model; per-model survival + per-model subset analysis reported (§Design+stats); vm100-down = wave abort + owner decision on the card, never a silent 3-candidate downgrade (§Arms) |
| T13 | Oracle READ leak during coding — T1 covers tamper, not read; one `ls` in a mounted sandbox reaches the suite | Phase-scoped lifecycle (§Scheduling phases 1–3): sealed files NEVER enter the agent-reachable sandbox — the harness executes them from harness-side storage; operative red-check — the harness asserts `tests-sealed/` ABSENCE inside the sandbox at code/fix build time, proven once per stack with a planted-bad mount (the assertion FAILS, red output pasted in setup evidence) before the first real run |
| T14 | Report-mangle leak — a default pytest report echoes the sealed test body verbatim (DA c2 §N-F1, measured: whole failing function incl. calls, asserts, `E` lines, file:line), so the fix phase could read the oracle through the report even with the files sealed | Report-mangle contract (§Scheduling phase 2, §Oracle, B5, T9): the report written into the sandbox carries ONLY {pytest exit code, test IDs + status, one-line failure message (short expected/actual)}; operative mechanism — pytest `--tb=line -q` (or `--tb=no`) with `longrepr`/traceback text stripped from the JSON (v4 probe: `--tb=line` alone still echoes an assertion-expression line, so the JSON strip is the operative half). Operative red-check mirroring T13 — the harness asserts ZERO text overlap between sealed test file contents and any report written into the sandbox, planted-bad proof per stack BEFORE the campaign; red and green outputs pasted into setup evidence |

## §Reuse-first (F9)

Existing fleet bench machinery — one row per mechanism, reused / replaced / rejected (owner doctrine: reuse
first; a new mechanism beside an existing one that answers the same question is the standing defect):
- **`agent-town/infra/eval/effort-ab/`** (paired-A/B runner + grader `run.py` / `grade.py` — VERIFIED present this session, `ls`): REUSED as the harness starting skeleton for paired scheduling + grading, **copy-and-extend** — stated once: this bench's `harness/` is a copy of it, extended (not rewritten) for two-arm configs, 24 arm-runs across two hosts, and the sealed-oracle lifecycle (§Scheduling). Nothing else stands down.
- **konstant A/B loop** (E7 retro `01-research.md`; MC 13436 fleet record): its ACCOUNTING mechanics are reused (tokens_total from `usage`, per-call logs, re-run rule, held-out suites); its vanilla-vs-konstant single-arm spawn path is REPLACED by arm-a.yaml / arm-b.yaml.
- **DeepSWE harnesses** (named in the owner's Q7 verbatim): NOT reused — they bench serving configs, not workflows (different estimand); they coexist as lane co-tenants under the Q7 shared-16-slots rule.

## §Scheduling+sandbox

**Experiment repo — RESOLVED Q3** (owner: "bryn1/workflow-ab-bench, public now, sealed tests published
post-campaign (Recommended)"): **bryn1/workflow-ab-bench**, created PUBLIC NOW (README + harness skeleton);
task SPECS + clarifications public from the freeze commit; SEALED TEST FILES live only in the local sandbox
until the campaign ENDS, then are pushed. Public scope per evidence-C3 item 2 (owner: "Harness + specs +
sealed tests + logs + results only (Recommended)").
```
harness/            # runner + arm configs (arm-a.yaml, arm-b.yaml), pinned sampling params
tasks/<id>/         # spec.md, clarifications.md — public from freeze
tests.lock          # public at freeze: SHA-256 per sealed test file (contents withheld, see §Oracle)
runs/<run_id>/      # raw API call logs, candidate trees, patches, pytest JSON
results/            # runlog.jsonl, analysis.md, host-context.jsonl, freeze-commit note
sandbox/<task>/<arm>/  # repo clone at pinned HEAD + isolated venv per run; NEVER a shared checkout
# NOT in the public repo until campaign end (harness-side storage only): tests-sealed/<id>/ file contents
```
**Sandbox rules:** every clone of the target repo lives under `sandbox/` only; one fresh venv per arm-run;
nothing inside the fleet's product repos is touched. **Run-isolation rules (N-F3):** per-run port namespace —
every arm-run gets a harness-assigned private port range for its API checks + rendered-UI (Playwright) test
checks, so no two concurrent runs can collide on test ports (the lane rules bound model slots, not
test-execution overlap); per-test-run timeout — a sealed-suite execution exceeding the timeout is killed and
classified as harness-error with the bounded re-run of §Oracle, never an arm fail.

**Sealed-oracle mount lifecycle (F4 — replaces v2's "sealed tests mounted read-only into the run"). Three
numbered phases, every arm-run:**
1. **Code / fix phase:** the sealed test files are NOT inside the agent-reachable sandbox at all — they live  only in harness-side storage outside the sandbox tree; arm coders, the B3 selector and fixers cannot list  or read them.
2. **Test phase (A6/B4 and every fix re-test):** the harness process (outside agent shell reach) runs the  sealed suite from harness-side storage read-only, after per-run hash re-verification (§Oracle), and  writes ONLY the report into the sandbox, bounded by the **report-mangle contract (N-F1)**: the report  contains ONLY {pytest exit code, test IDs + status, one-line failure message (short expected/actual)}.  Operative mechanism: pytest `--tb=line -q` (or `--tb=no`) with `longrepr`/traceback text stripped from  the JSON (measured: a default `-q` report echoes the whole failing test body — sealed source; even  `--tb=line` adds an assertion-message line — DA c2 §N-F1 + `.tmp/pytest-probe-c3/`, this dir). No  assertion body, traceback line, or file excerpt ever crosses. T14 is the operative red-check.
3. **Report / fix phase (A7/B5):** the fixer consumes the report only (T9); the next test phase repeats  phase 2. The phase-1 claim has an operative red-check (T13): absence asserted per build, planted-bad  failure proven once per stack before the campaign.

**Scheduling/preemption rules — RESOLVED Q7 (SUPERSEDES v1's "DeepSWE benches KEEP PRIORITY, abort in-flight"
rule), owner verbatim: "this session and deepswe bench sessions (vanilla and konstant on session) share
lane E, the 16 slots may be used according to the current rules."** Operative rule: this campaign and the two
DeepSWE bench sessions SHARE Lane E's 16 sequence slots under the CURRENT fleet rules — lane-load pre-flight
GO/HOLD, running+N ≤ 16, lane-watch on HOLD; no priority claim in either direction and no abort-in-flight rule.
On the 3090: llama-swap queue only, no priority claim; foreign-model swaps count as queue-wait (T11), and the
harness probes `/v1/models` loaded-state before and after every 3090 wave (pinned model `qwen4-35b-a3b` @
http://192.168.5.230:8090). Lane E coder spawns obey lane-load pre-flight + lane-watch (running+N ≤ 16).
Arm B = 6 candidates fixed (Q5: owner task message + ratification, both verbatim in §Open-owner-decisions):
3 API calls queued on the 3090 + 3 on Lane E; one 3090 wave at a time; vm100-down rule in §Arms (F2).
**Period — RESOLVED Q8 (owner verbatim: "If the research is concluded earlier that is ok, maximum period is
1 month"):** hard stop 1 month, early close allowed. Week 1 = harness build + pilot (Q2); remainder = 6+6
paired tasks. Orchestrator logs one-line intervention rows; owner confirms weekly (Q8).

## §Run-log schema

One JSONL row per arm-run (`results/runlog.jsonl`); phase-level detail in `runs/<run_id>/phases.jsonl`
(same field names, per-phase). Row (`model_ids` pinned per Q4/Q6; `selection_log` per F2;
`api_wall_seconds` + `queue_wait_seconds` replace the F5-dropped fields; host utilization lives in the
per-wave `results/host-context.jsonl`, never in run rows):
```json
{"run_id":"T07-armB-r1","task_id":"T07","task_type":"add","arm":"B","pilot":false,
 "ts_prompt":"2026-12-20T22:04:11Z","ts_final":"2026-12-21T02:11:47Z",
 "model_ids":{"coder":"qwen4-35b-a3b|qwen3.8-flash-next","architect":"qwen3.8-flash-next"},
 "selection_log":[{"candidate":"C1","model":"qwen4-35b-a3b","disposition":"discarded"},
                  {"candidate":"C2","model":"qwen4-35b-a3b","disposition":"integrated"},
                  {"candidate":"C3","model":"qwen4-35b-a3b","disposition":"discarded"},
                  {"candidate":"C4","model":"qwen3.8-flash-next","disposition":"integrated"},
                  {"candidate":"C5","model":"qwen3.8-flash-next","disposition":"discarded"},
                  {"candidate":"C6","model":"qwen3.8-flash-next","disposition":"discarded"}],
 "serving_config_hash":"sha256:...","lane":"vm100+spark","sampling":{"temp":0.2,"top_p":0.95},
 "repo_head":"<sha>","sealed_suite_hash":"sha256:...","fix_rounds":1,
 "first_pass":false,"final_pass":true,"pass_rerun":null,"defects_first":3,
 "tokens_total":284300,"api_wall_seconds":{"vm100":1180,"lane_e":2010},"queue_wait_seconds":900,
 "orchestrator_seconds":540,"human_minutes":10,
 "t_first_candidate":410,"t_first_pass":13100,"t_final_pass":14856,
 "candidate_file_diff":"4/6 distinct","notes":""}
```
Example self-consistent per F14 (v2's contradictory example row retired): green-after-fix means
`t_first_pass` is the first green sealed run — inside the fix round — and NON-null; `pass_rerun` is null
because re-runs exist only for cap-reached FAILs (a FAIL row carries 0/1).

## §Open-owner-decisions list

ALL RESOLVED by the owner 2026-12-16 (web-UI answers, verbatim below). No open items remain; nothing new was
raised as Q9 while integrating v3. Traceability (F7): v2's Q-numbers re-ordered the evidence-C3 item list;
the mapping is Q1↔item 1, Q2↔item 3, Q3↔item 6, Q4↔item 5, Q5↔the "Q5 ratification" section, Q6↔item 7,
Q7↔item 8, Q8↔item 9; evidence-C3 items 2 and 4 were rulings v2 carried without a row — they get rows below.

- **Q1 ADD-target repo — RESOLVED:** owner: "bostadsratt (Recommended)" → bryn1/bostadsratt; alternates dropped.
- **Q2 Scale — RESOLVED:** owner: "Pilot 4 tasks, then scale to 6+6 paired (Recommended)".
- **Q3 Repo name/publication — RESOLVED:** owner: "bryn1/workflow-ab-bench, public now, sealed tests published post-campaign (Recommended)" → repo created public now (README+harness skeleton); specs+clarifications public from freeze; sealed test files pushed only at campaign end (§Scheduling+sandbox, §Oracle, §Task corpus, T2).
- **Q4 vm100 model — RESOLVED:** owner: "If not up, deploy it (Recommended)" — moot: llama-swap on http://192.168.5.230:8090 lists model id `qwen4-35b-a3b` ("Qwen4-35B-A3B Strata (fallback engine)"), status loaded; VERIFIED by probe 2026-12-16 (host 192.168.5.230 = vm100, ssh alias `vm100`, user a3090; re-probed at v2 authoring, still loaded). Pinned in §Arms/§Run-log-schema. New operative risk (foreign swap eviction) added as T11 + §Scheduling.
- **Q5 Arm B candidate count — RESOLVED (F7: both verbatim artifacts now in evidence-C3-owner-decisions.md, "Q5 ratification (2nd owner round, 2026-12-16)" section):** owner's original task message (verbatim): "Spawn several subagents on vm100 gpu 3090 qwen 4 35ba3b and qwen 3.8 flash next on spark pairs. perhapes 3 on each gpu per coding task." AND the ratification answer (verbatim): "Yes: fixed 6 = 3+3 across the two GPUs (Recommended)" → fixed 6 = 3+3 (§Arms B2, §Scheduling); per-model survival logged (F2).
- **Evidence-C3 item 2 public scope — RESOLVED (row added per F7):** owner: "Harness + specs + sealed tests + logs + results only (Recommended)" → honored in §Scheduling+sandbox (repo layout) and §Oracle.
- **Evidence-C3 item 4 Arm-A fairness — RESOLVED (row added per F7):** owner: "Exactly today's workflow (Recommended)" → Arm A (§Arms) is exactly the current fleet workflow, no arm-A-only conveniences; the DA gate verified it honored.
- **Q6 Rubric judge — RESOLVED:** owner: "flash-next, anonymized side-by-side pairs (Recommended)" → secondary rubric judged by qwen3.8-flash-next, anonymized side-by-side; T7 same-family caveat stays (§Oracle).
- **Q7 Scheduling/preemption — RESOLVED (verbatim custom answer):** "this session and deepswe bench sessions (vanilla and konstant on session) share lane E, the 16 slots may be used according to the current rules." → v1's "DeepSWE benches KEEP PRIORITY, abort in-flight" rule SUPERSEDED; shared Lane E 16-slot use under current fleet rules operative (§Scheduling+sandbox). v2's gloss that "contention shifts timing not pass/fail" is RETIRED as refuted by fleet record MC#509.14 (F6) — the owner's verbatim ruling above is unchanged.
- **Q8 Human-minutes — RESOLVED (verbatim custom answer):** "orchestrestrator notes, you confirm weekly. If the research is concluded earlier that is ok, maximum period is 1 month" → orchestrator logs one-line intervention rows; owner confirms weekly; early close allowed; hard stop 1 month (§Metrics, §Scheduling).

## §External-evidence

Transfer rule (workflow-research hardware labels): every row below was published on OTHER stacks
(frontier API models, smaller open models) — "true in published benchmarks" ≠ "true for OUR fleet";
that gap is precisely what this experiment measures. Fleet-internal rows are labeled [FLEET-RECORD].

- **E1 [VERIFIED] Agentless — arXiv:2407.01489 (Xia, Deng, Dunn, Zhang; v2 2024-10-29).** The literature
  form of the owner's hypothesis: a non-agentic pipeline beating agentic plan-first systems.
  "Do we really have to employ complex autonomous software agents? … Agentless employs a simplistic
  three-phase process of localization, repair, and patch validation, without letting the LLM decide
  future actions or operate with complex tools. … the simplistic Agentless is able to achieve both the
  highest performance (32.00%, 96 correct fixes) and low cost ($0.70) compared with all existing
  open-source software agents!" — abstract. Note: SWE-bench Lite scope, bug-fix tasks, one-shot patch
  pipeline — NOT a claim that planning-first is unnecessary for feature work on any model.
  https://arxiv.org/abs/2407.01489 (fetched 2026-12-16). Transfer to qwen3.8-flash-next / 35B-A3B: UNVERIFIED.
- **E2 [VERIFIED] SWE-bench Verified — OpenAI blog, 2024-08-13.** Oracle discipline for this protocol:
  "we launched a human annotation campaign with professional software developers to screen each sample
  of the SWE-bench test set for appropriately scoped unit tests and well-specified issue descriptions. …
  a subset of the original test set from SWE-bench, consisting of 500 samples verified to be
  non-problematic by our human annotators. … the model's generated patch is applied to the codebase and
  then the FAIL_TO_PASS and PASS_TO_PASS unit tests are executed. … In practice, we expect the baseline
  solve rate of a typical human software engineer to be lower than 100%." Also its own honesty note:
  "The increase in performance when evaluating on SWE-bench Verified may partly be explained by shifting
  the distribution toward easier samples." Adopted in §Oracle: independent authorship, scope screening,
  hash-pinned freeze, FAIL_TO_PASS/PASS_TO_PASS shape, no 100%-ceiling assumption.
  https://openai.com/index/introducing-swe-bench-verified/ (fetched via firecrawl, 2026-12-16).
- **E3 [VERIFIED] CodeT: Code Generation with Generated Tests — arXiv:2207.10397.** Best-of-N with an
  execution-based validator — the mechanism behind Arm B's sealed-test-after-candidates choice:
  "CodeT … leverages the same pre-trained language models to automatically generate test cases for the
  code samples … and performs a dual execution agreement … CodeT can significantly improve the
  performance of code solution selection over previous methods, achieving remarkable and consistent
  gains across different [benchmarks]." (HumanEval/MBPP/APPS/CodeContests — single-function generation,
  not repo-level tasks.) https://arxiv.org/abs/2207.10397 (fetched 2026-12-16).
- **E4 [VERIFIED] SWE-agent — arXiv:2405.15793 (v3, NeurIPS-era).** Evidence that harness/interface
  design, not just model, moves results — a confound this protocol controls by pinning harnesses per arm:
  "SWE-agent's custom agent-computer interface (ACI) significantly enhances an agent's ability to create
  and edit code files, navigate entire repositories, and execute tests … achieving state-of-the-art
  performance on both with a pass@1 rate of 12.5% and 87.7%." (SWE-bench / HumanEvalFix, 2024-era GPT-class
  backbones.) The abstract is about the ACI, NOT a planning ablation — do not over-read it as one.
  https://arxiv.org/abs/2405.15793 (fetched 2026-12-16).
- **E5 [VERIFIED] AutoCodeRover — arXiv:2404.05427 (ISSTA 2024).** A structured SE workflow (AST-aware
  search, optional spectrum-based fault localization) beating an agent on efficacy AND cost:
  "increased efficacy in solving GitHub issues (19% on SWE-bench-lite), which is higher than the efficacy
  of the recently reported SWE-agent. In addition, AutoCodeRover achieved this efficacy with significantly
  lower cost (on average, $0.43 USD)." Supports "less agentic structure can be cheaper at equal-or-better
  reliability" — for bug-fix tasks; greenfield/feature-add evidence is absent in the published record.
  https://arxiv.org/abs/2404.05427 (fetched 2026-12-16).
- **E6 [FLEET-RECORD] VS-comp A/B (fleet memory id 23f3d2e0…, blessed 2026-12-13).** One raw
  qwen3.8-flash-next call produced a game that booted clean but whose core game loop was
  "dead-on-arrival from a single statement-ordering defect… invisible to boot/smoke checks. The
  full-pipeline build of the same brief… passed every gameplay leg." n=1, same model family as our Arm A —
  prior evidence FOR the pipeline (H1b shape), not a controlled A/B. Verifiable via kb_recall.
- **E7 [VERIFIED — local file] konstant A/B retro, `repo_analasys/.audits/202611191219-c628314d/out/01-research.md` (2026-11-19, DA-gated SHIP).**
  Its recommendations bind this design: "Held-out tests written by neither arm"; "pass@1 AND pass^k,
  n≥5 runs per cell" (we compromise at n=6+1 rerun — see caveats); token/tool-call accounting;
  "Judge/evaluator from a different model family" (→ T7, Q6); contamination control.
  Read this session; quoted lines at L74–L108.
- **E8 [VERIFIED-as-absence] No published strict paired plan→code vs code-first A/B found.**
  Instrument: firecrawl `/v1/search` on 2026-12-16, queries "LLM agent planning phase ablation direct
  code generation arxiv SWE-bench" and best-of-N/evocode variants; top hits were benchmark papers
  (SWE-bench+/CL), no controlled planning-phase A/B on coding workflows. Blind spots: search coverage
  is capped and keyword-bound; a differently-worded paper could exist. Consequence: this fleet
  experiment's pairing design is a genuine gap-filler, and E1/E5 comparisons (pipeline-vs-agent across
  papers) are exactly the unpaired evidence it replaces.

## §Not-recommended (deliberately NOT measured)

- **Long-horizon maintainability of generated code** (weeks of follow-on commits) — rubric score is a
  snapshot proxy; measuring real maintenance needs months, not the owner's 1-month cap (Q8).
- **Real-user acceptance / UX quality** of the Swedish views — sealed UI checks assert presence/correctness of
  matched/unmatched states, not user satisfaction.
- **Absolute model-card numbers / SWE-bench parity** — this is an arm-vs-arm paired comparison on our tasks;
  contamination + small-n make cross-report score comparisons invalid (E7 lesson).
- **Debate/multi-agent-refinement variants, prompt-engineering sweeps, more than 6 candidates, other
  model families** — each is a new treatment; adding any changes the estimand. One manipulation only.
- **Planning-quality as an independent mediator** (did the plan itself cause the win?) — attribution needs
  within-arm ablation (e.g. Arm A minus DA gate) = a second experiment; noted as future work (F1).
- **Cost in money terms** — no per-token price exists for self-hosted lanes; token counts and
  `api_wall_seconds` are the ledger; electricity amortization is noise at this scale.

## §Revision-log (DA gate FIX cycles 1–3; F15–F19 = cycle-3 fixes per DA-verdict-c2 §Fix list)

| ID | Sev | Where/how fixed |
|------|-----|------------------------|
| F1 | P1 | §Hypotheses H1a restated + explicit adoption clause (B-win ⇒ adopt the OWNER'S BUNDLE as specified, costs included; NOT the general "planning unnecessary" claim); mediation stays §Not-recommended |
| F2 | P1 | §Arms B3 `selection_log` (per-candidate source model + disposition), §Run-log schema `selection_log`, §Design+stats per-model survival + per-model subset analysis (reported, never gated), T12 row, vm100-down rule in §Arms |
| F3 | P1 | T9 rewritten — fixer sees ONLY failing test names + pytest assertion output + own tree, never sealed source, both arms; §Oracle states `first_pass` AND `final_pass` measured with the source sealed |
| F4 | P1 | §Scheduling+sandbox sealed-oracle mount lifecycle as 3 numbered phases (sealed files outside agent reach during code/fix; harness runs them read-only from harness-side storage; only the report written into the sandbox) + T13 red-check |
| F5 | P1 | §Metrics + §Run-log schema: `gpu_seconds_3090`/`lane_wall_seconds` DROPPED; `api_wall_seconds` (client-observed per-call latencies) + `queue_wait_seconds` + unchanged `tokens_total`; host utilization as per-wave CONTEXT (`host-context.jsonl`); §Question cost wording updated |
| F6 | P1 | T6 rewritten — contention CAN break calls (fleet record MC#509.14, kb row VERIFIED via kb_recall); retry-once with backoff on transport failure, failed-candidate re-spawn allowance logged, queue-vs-work wall split; reliability stays timing-blind; v2's refuted gloss also corrected in the Q7 row |
| F7 | P1 | §Open-owner-decisions Q5 row now cites BOTH verbatim artifacts (owner task message + ratification option, both in evidence-C3); evidence-C3 items 2 and 4 got ruling rows; Q↔evidence mapping stated |
| F8 | P2 | §Task corpus freeze proof: corpus+lock commit PUSHED to bryn1/workflow-ab-bench AND SHA on MC 13487 trail (outside producer-only reach, MC 11509 D2); D2 mechanism named considered-and-not-routed (D3 scope cap); rejected alternatives named, not re-proposed |
| F9 | P2 | §Reuse-first section (new) — effort-ab harness reused as skeleton, konstant loop accounting reused / spawn path replaced, DeepSWE harnesses not reused with reason |
| F10 | P2 | §Metrics renamed to `pass_rerun` with a coherent definition (re-run of cap-FAIL only); §Run-log example fixed; the un-met E7 pass^k leg → §Accepted-limitations AL-1 |
| F11 | P2 | §Design+stats tie-premise caveat row (D=8 → 8/8 p=0.0078, 7/8 → p=0.070; expected D≈6/12 at ~50/50); verified sign-test math lines kept UNTOUCHED |
| F12 | P2 | T5 operative check — `git grep` of each ADD spec's feature terms vs the pinned bostadsratt HEAD, zero-hit output into the freeze evidence file |
| F13 | P2 | §Oracle screening leg (independent `test`-profile reviewer child pre-freeze) + planted-red leg (each suite MUST fail a planted-bad reference patch before freeze, red output pasted) |
| F14 | P2 | §Run-log schema example made self-consistent (`t_first_pass` non-null for green-after-fix; `pass_rerun` null there) |
| F15 (c2 N-F1) | P1 | Fix-item 1 — report-mangle contract: the report written into the sandbox carries ONLY {pytest exit code, test IDs + status, one-line failure message (short expected/actual)}; operative mechanism pytest `--tb=line -q`/`--tb=no` + `longrepr`/traceback stripped from the JSON. Applied coherently at §Scheduling phase 2, §Oracle, B5, T9; new T14 zero-overlap red-check (planted-bad per stack before campaign; red+green into setup evidence); §Oracle seal sentence now places the REPORT contract explicitly inside the seal |
| F16 (c2 N-F3) | P1 | Fix-item 2 — §Oracle pass/fail sentence: non-assertion outcomes (pytest exit 2/3/4 + 5, or exceeded test-run timeout) = harness-error with ONE bounded re-run mirroring T6, NEVER an arm fail [TESTED — DA c2 demo, out/.tmp/pytest-demo/; re-probed: .tmp/pytest-probe-c3/] + §Scheduling sandbox rules: per-run port namespace + per-test-run timeout (exceeded → harness-error) |
| F17 (c2 N-F2) | P2 | Fix-item 3 — T4↔T11 criterion: serving-config hash scope = the PINNED model's config (model-id + engine args) only; foreign llama-swap loaded-list churn = expected queue-wait event (T11); T4 invalidation triggers on pinned-model change only |
| F18 (c2 N-F4) | P3 | Fix-item 4(i) — T13 wording harmonized with §Scheduling phase 1/2: sealed files NEVER enter the sandbox; the harness executes them from harness-side storage |
| F19 (c2 N-F5) | P3 | Fix-item 4(ii)+(iii) — §Run-log example `selection_log` lists ALL 6 candidates (C1–C6, per the "every candidate" mandate); §Reuse-first states copy-and-extend once |

N1–N8 (noted-not-gated): N1 (anonymization mechanics) and N2 (serving-config hash definition) absorbed
inline (§Arms B3, T4); N3–N8 accepted as-is — N6's null-direction prior is already carried by the
§Design+stats underpowered-to-detect readout rule.

## §Accepted-limitations

| # | From | Limitation — why not absorbable without re-scoping |
|---|------|-----------------------------------------------------|
| AL-1 | F10 | E7's pass^k leg (ALL k independent runs succeed, n≥5 per cell) is NOT run: k=5 turns 24 arm-runs into ~5× that, outside the Q2-ratified 6+6 scale and the Q8 1-month cap — changing either re-scopes owner-ratified parameters. v3 absorbs the fixable half (honest rename `pass_rerun` = cap-FAIL re-run consistency, coherent schema) and states HERE, in the doc, that E7's pass^k definition is not met at this budget. |

This is the only P2 residue that cannot be absorbed without touching the estimand or the owner-ratified
scale/period; every other F8–F14 component is fixed in §Revision-log.

# v4 — awaiting DA gate (cycle 3, final)
