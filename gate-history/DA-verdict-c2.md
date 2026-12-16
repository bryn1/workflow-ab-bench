# DA-VERDICT-C2 — gate of RESEARCH-protocol-v3.md (MEASUREMENT PROTOCOL v3, MC 13487, cycle 2)

Adversarial re-gate by the `devils-advocate` profile (agent-5), 2026-12-16. Scope per gate brief: (1) refute each
claimed F1–F14 fix by opening the named § and testing the mechanic; (2) hunt NEW defects introduced by the fixes;
(3) settled items (sign-test math, §External-evidence fetch-quotes) not re-litigated — USE judged only.

**Headline:** v3 is a strong revision — 12 of 14 claimed fixes verified CLOSED at mechanic level, owner-ruling
quotes verbatim-faithful, AL-1 honestly scoped, no owner-ruling wording drift. But the F3 fix does not close its
hole: v3's own report contract (§Scheduling phase 2) writes "pytest assertion output" into the agent-reachable
sandbox, and pytest's failure report quotes the sealed test's body verbatim — measured this session (§N-F1). That
re-opens exactly the overfit-repair contamination F3 exists to close, so §Oracle's claim "no agent child in either
arm ever holds the sealed test source" is false as specified. Two further run-day defects have no owner (§N-F2,
§N-F3). All three are one-line/wording fixes, estimand untouched → FIX (surgical list at bottom).

## §Claimed-fix audit (one row per F-id; evidence = v3 line-refs re-read this session)

| F-id | Claimed fix status | Evidence + mechanic verdict |
|------|--------------------|------------------------------|
| F1 | CLOSED | L28 adoption clause is operative text ("licenses replacing … with the OWNER'S BUNDLE exactly as specified … costs included"; "does NOT license the general claim"); mediation → L294–295. Aliasing closed. |
| F2 | CLOSED | `selection_log` mandatory "every candidate" L52; schema field L179/L186–188; subset analysis is DEFINED not promised (L107: per-subset final_pass direction, descriptive counts, cells-small caveat); T12 L126; vm100-down = wave-abort + owner-decision, never silent downgrade (L61–64). Minor: example logs 3/6 candidates (N-F5, cosmetic). |
| F3 | **OPEN** | Wording is coherent across B5 L54, §Oracle L75, T9 L123, §Scheduling L159 — and the mechanic contradicts it: "failing test names + **pytest assertion output**" carries the sealed test source itself (measured §N-F1). Fixer can read the oracle body through the report → primary-endpoint contamination F3 exists to prevent. |
| F4 | CLOSED (mount) | Lifecycle L156–160 walkable on a real timeline: code phase — files outside sandbox, absence asserted per build (L160); test phase — harness-side read-only exec + hash re-verify (L159); fix phase — report only. T13 red-check operative (planted-bad mount, red output pasted, once per stack, L127). Only moment sealed info enters the tree is the report → filed as F3-OPEN/N-F1, not double-counted here. |
| F5 | CLOSED | Grep: `gpu_seconds_3090`/`lane_wall_seconds` occur ONLY in retirement rows (L89 "Replaces … DROPPED", L307 log) — zero operative use. §Metrics: every metric has a capture mechanism (L82–99: usage-field / client-observed latency / queue time / phase spans / harness timestamps); utilization = context file L91; §Question updated L20; no stats row references dropped fields. |
| F6 | CLOSED | T6 L120 operative: transport failure → harness-error, retry-once + backoff, re-spawn allowance logged, "never counted as an arm fail"; MC#509.14 fleet record cited; refuted v2 gloss retired in Q7 row L216. (Env-class failures remain unowned → N-F3, new, not a regression of this row.) |
| F7 | CLOSED | evidence-C3 L24–27 now carries BOTH verbatim artifacts; Q5 row L212 quotes them — eye-compared: "perhapes 3 on each gpu per coding task." and "Yes: fixed 6 = 3+3 across the two GPUs (Recommended)" verbatim incl. typo. Item-2/item-4 rows added L213–214; Q↔item mapping L204–206 re-checked against evidence-C3 items 1–9: all correct. |
| F8 | CLOSED | L70: push to public repo AND SHA on MC-13487 append-only trail; pre-run verify reads `git show <freeze-SHA>:tests.lock` — cryptographically pinned content, not mutable HEAD (L75); D2 named considered-and-not-routed with D3 reason; rejected alternatives restated as rejected. Chain closes producer-reach. |
| F9 | CLOSED | §Reuse-first L129–135: three rows, reused / replaced-with-reason / rejected-with-reason; nothing added beside an existing mechanism silently. (L133 internal tension "copy of it" vs "EXTENDED (not rewritten)" → N-F5 cosmetic.) |
| F10 | CLOSED | `pass_rerun` L85 definition coherent with §Design+stats L109 and schema example L191 (null on a green-after-fix run; 0/1 only on cap-FAIL); E7 gap cross-referenced from 3 locations (L85, L124, L326). |
| F11 | CLOSED | L106 tie-premise row present; arithmetic re-checked this session: D=8 → 2/2⁸=0.0078, 7/8 → 2·9/2⁸=0.0703, expected D≈6 of 12 at ~50/50. Base sweep untouched per brief. |
| F12 | CLOSED | T5 L119: named instrument (`git grep` feature terms vs pinned bostadsratt HEAD), zero-hit output into freeze evidence file. Negative claim carries its instrument. |
| F13 | CLOSED | §Oracle (a) independent-reviewer screening leg + (b) planted-red leg, red output pasted before freeze, "a suite that stays green is rewritten and re-planted" (L75, full line read untruncated). Residual: planted-bad patch author unspecified — fleet rule doesn't require it; noted-not-gated. |
| F14 | CLOSED | Example L183–195 self-consistent: first_pass=false, final_pass=true, fix_rounds=1<cap, pass_rerun=null, t_first_pass=13100 non-null < t_final_pass=14856, defects_first=3. Note L197–199 states the invariant. |

AL-1 (§Accepted-limitations): honestly scoped, no smuggling. pass^k stated NOT met in §Metrics L85, T10 L124 and
AL-1 L326; the "why" (Q2 scale / Q8 cap are owner-ratified) is true to evidence-C3 items 3/9. E7's warning is
neither re-introduced nor diluted. CLOSED.

Versioned-truth: v2 carries `SUPERSEDED — DO NOT USE` banner (v2 L1, checked this session). §External-evidence
byte-identity v2↔v3 re-diffed by me (not just accepted): identical.

## §New findings (introduced or exposed by v3)

| # | Sev | § ref | Defect (falsifiable) |
|---|-----|-------|----------------------|
| N-F1 | P1 | §Scheduling phase-2 L159; §Oracle L75; B5 L54; T9 L123 | The report written into the sandbox contains the sealed test source verbatim: measured this session — default pytest `-q` on a failing test echoes the whole failing function (call `register_fee(amount=2500, tenant="T1", monthly=True, swedish_label="Månadsavgift")`, every executed assert, `>`-marked failing line, `E` rewritten expectations, file:line); collection errors echo import lines too. Over 2 fix rounds × all failing tests, the fixer reconstructs the oracle → overfit-to-test repair on `final_pass`, exactly the F3 harm. "no agent child … ever holds the sealed test source" (L75) is CONTRADICTED by the report contract. |
| N-F2 | P2 | T4 L118 vs T11 L125 | Serving-config hash is defined "over the per-leg serving manifest … llama-swap loaded-models list for :8090" — a list T11 says legitimately churns (foreign `forseti-31b-it` ttl600 swaps; evidence-C3 probe: 3 of 4 listed models foreign). "any unexpected serving-config change invalidates the affected day's runs" (T4) defines no expected/unexpected criterion, so the same forseti eviction is simultaneously "recorded as queue-wait" (T11) and a day-invalidator (T4): run-day data is either destroyed routinely or kept silently. |
| N-F3 | P1 | §Oracle pass/fail L75 + §Metrics L82–83; T6 L120 | Sealed-suite NON-assertion failure modes have no owner: measured this session — collection error exits 2 (assertion failure exits 1), and "Pass/fail = pytest exit code" mechanically grades env breaks (missing venv dep, flaky import) as an ARM FAIL on the primary endpoint; nothing assigns per-run ports though runs do API checks + rendered-UI (Playwright) checks and task pairs may overlap in time (lane rules bound model slots, not test-execution overlap); no test-run timeout rule exists. T6's harness-error class is LLM-transport-scoped (timeout/5xx/conn) only. This is the run-day failure mode of the fleet failure-taxonomy (§10: acceptance criterion untested / §5 environment-as-assumption) still unowned in v3. |
| N-F4 | P3 | T13 L127 vs §Scheduling phase-2 L159 | T13 says sealed files are outside the sandbox "outside the harness-run test step" — implying presence during the test step; phase 2 says they NEVER enter the sandbox (harness executes from harness-side storage, only the report crosses). Contradiction in wording only; harmonize. |
| N-F5 | P3 | L186–188; L133 | (i) schema example logs 3 of 6 candidates while L52 mandates "every candidate"; (ii) "The new harness/ is this bench's copy of it" sits awkwardly beside "EXTENDED (not rewritten)" — say copy-and-extend once, or extend-in-place. |

## §What I re-instrumented vs accepted (truth-audit rule)

Re-ran myself this session: pytest failure-report leak (live run, exit codes 1 vs 2 captured, report text
saved `.tmp/pytest-demo/fail_report.txt`); §External-evidence v2↔v3 byte diff (identical); v2 SUPERSEDED banner
(head); old-metric grep sweep (retirement rows only); F7/F8 quotes eye-compared verbatim to evidence-C3 incl.
typos; F11 arithmetic (0.0078 / 0.0703 / D≈6); full untruncated read of the long §Oracle line 75 (planted-red leg
completes correctly). Accepted per brief: §External-evidence fetch-quotes (producer-verified; USE judged), bostadsratt
public status [GIVEN], llama-swap loaded-state (evidence-C3 carries the curl; no vm100 grant in this brief),
sign-test base sweep (settled cycle-1).

## §Fix list for v4 (surgical — this is all of it)

1. **Report mangle (closes F3/N-F1).** In §Scheduling phase 2 + T9 + B5 + §Oracle: define the report to contain
   ONLY {pytest exit code, test IDs + status, one-line failure message (short expected/actual)} — run pytest
   `--tb=line -q` or `--tb=no` and strip `longrepr`/traceback text from the JSON; add a red-check mirroring T13:
   assert ZERO text overlap between sealed test files and any report written into the sandbox, planted-bad proof
   per stack before campaign.
2. **Harness-error class for suite runs (closes N-F3).** One rule where §Oracle's "Pass/fail = pytest exit code"
   sits: non-assertion outcomes (collection error / internal error / timeout — pytest exit 2/3/4, measured) classify
   as harness-error with a bounded re-run, never an arm fail (mirrors T6); plus sandbox rules: per-run port
   namespace and a test-run timeout.
3. **T4↔T11 criterion (closes N-F2).** Define the serving-config hash scope to the PINNED model's config (model-id
   + engine args) only; foreign loaded-list churn = expected queue-wait event (T11); invalidation (T4) triggers on
   pinned-model change only.
4. P3 polish while touching those lines: example selection_log lists all 6 candidates (N-F5i); T13 wording →
   "never enter the sandbox; the harness executes them from harness-side storage" (N-F4); L133 one-word alignment
   (N-F5ii).

## §Verdict rationale

RECONSIDER is not warranted — the protocol decides the owner's bundle question as framed and the estimand is
intact. SHIP is not warranted while N-F1 lets the sealed oracle reach the fixer through the report the fix phase
consumes (primary endpoint), and N-F3 can mechanically grade env breaks as arm fails on that same endpoint. All
findings are mechanism-wording fixes with no estimand or owner-parameter change → one more revision.

# CONFIDENCE: 0.72
# JUDGED: 9fed4262833df7784f8819d86648bf832a5fdc1018fec0e58ff4b221122ede93
# VERDICT: FIX
