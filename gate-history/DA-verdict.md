# DA-VERDICT — gate of RESEARCH-protocol-v2.md (MEASUREMENT PROTOCOL v2, MC 13487)

Adversarial gate by the `devils-advocate` profile (agent-3), 2026-12-16. Question attacked: can this
protocol, executed, answer the owner's question (is the current plan→architect→DA-gate→single-coder workflow
replaceable by his proposed code-first 3+3 workflow) on our stacks, with honest caveats?

**Headline:** the core design is sound — paired tasks, sealed oracle, sign test with correct small-n math,
effect-size-first readout, underpowered-≠-equivalence honesty. It CAN decide the bundle question as framed.
But seven defects attack the primary endpoint's integrity or the ruling record: a model confound inside
Arm B, a sealed-test visibility contradiction (T9 vs Q3), an unspecified oracle-mount lifecycle, two cost
metrics unmeasurable-as-specified on shared hardware, a T6 substance claim refuted by fleet precedent, and
a cited owner ruling with no verbatim artifact in the evidence file. All are absorbable by a v3 revision
without changing the estimand → FIX.

## Findings

| # | Sev | § attacked | Defect (falsifiable) | Fix (v3-absorbable) |
|---|-----|-----------|----------------------|---------------------|
| F1 | P1 | §Question, §Hypotheses H1a, §Arms | Estimand aliasing: B bundles 3 changes (no pre-plan, +6 candidate compute, post-code design; B has NO DA gate). A B-win licenses adopting the owner's proposed workflow WHOLESALE (6× coder compute, dual-host 3090 dependency) — it does not establish H1a's stated "planning before code is not a necessary step". Owner proposed the bundle himself (HANDOFF), so the estimand stands; the H1a wording overclaims attribution. | Restate H1a as bundle non-inferiority + explicit adoption clause ("B-win ⇒ replace A with B as specified, costs included"); mediation stays future work (§Not-recommended already rows it). |
| F2 | P1 | §Arms B2, §Threats | Model confound inside Arm B: 3/6 candidates come from `qwen4-35b-a3b` (different model), Arm A's coder is flash-next-only. A B-loss cannot be attributed to code-first vs weak-coder; no threat row covers it, and no rule defines Arm B when the 3090 is down mid-campaign (treatment silently becomes 3 candidates, one model). | Add T12; report per-candidate model in selection outcome (was a 35B candidate selected? B-reliability conditional on pool); define the vm100-down fallback as an explicit owner choice or wave abort. |
| F3 | P1 | T9 vs §Oracle/§Task corpus/§Scheduling (Q3) | Internal contradiction: sealed test CONTENTS are withheld from the public repo until campaign end (Q3, three sections), yet T9 attaches sealed test SOURCE to the fixer mid-run justified as "it is frozen public info by then" — false; it is withheld. Consequence: the PRIMARY endpoint `final_pass` is measured with the fixer able to read the oracle (overfit-to-test repair), while the seal protects only secondary `first_pass`. | Pick one: fixer sees failing-test output only (seal preserved, reword T9), or source-visible fix rounds stated honestly as identical both-arms treatment + owner ruling appended. |
| F4 | P1 | §Scheduling ("sealed tests mounted read-only into the run"), T1 | Oracle-READ leak during coding is unspecified: arm coders/fixers are agent children operating inside the sandbox where the suite is mounted, and the fix-loop re-runs pytest itself; one `ls` reaches the oracle. T1 covers oracle TAMPERING (hashes), not reading. | Phase-scoped mount: harness copies tests in only for the test-run step, outside agent shell reach; add a planted-red check — a coder child's attempt to read the suite must fail, red evidence pasted (fleet "gate must go red" rule). |
| F5 | P1 | §Metrics `gpu_seconds_3090`, `lane_wall_seconds` | Both unmeasurable-as-specified under sharing: continuous batching on shared llama-swap/Lane E means our request span co-carries OTHER sessions' work (two DeepSWE campaigns + Lane E's whole fleet; the 3090 additionally hosts the DeepSWE strata engine and image-gen per HANDOFF — tenants OUTSIDE the llama-swap queue); a 5 s nvidia-smi sampler cannot attribute utilization per run; excluding queue-wait does not separate co-executing co-tenants. | Rename to `request_span_seconds_3090/lane_e` + co-tenancy report; state plainly that `tokens_total` (per-response `usage`) is the only cleanly attributable cost line. |
| F6 | P1 | T6 | "Substance unchanged: contention shifts timing only, not pass/fail" is REFUTED by fleet precedent: MC#509.14 (kb, fleet memory) — a colliding run's contention made most calls instant-fail and destroyed an A/B arm verdict; transport failures under load (timeout/5xx) would kill B2 candidates or fail A6 runs and enter pass/fail. | Add operative rule: transport-level failures (timeout/5xx/conn) classify as harness-error with bounded re-issue, never as arm fail; report per-wave contention (running/16) beside every run row. |
| F7 | P1 | §Open-owner-decisions Q5; evidence-C3-owner-decisions.md | Ruling with no verbatim artifact: Q5's cited quote "perhapes 3 on each gpu" + the 6=3+3 default — grep over the out dir finds that string ONLY inside v2 itself; evidence-C3 records nine owner answers, none is a candidate-count question. Never-invent-authority: the artifact is missing from the evidence file (may live on the MC 13487 trail — not reachable from this seat). Traceability slip beside it: evidence ruling #4 ("arm-a fairness: Exactly today's workflow") is honored in §Arms but absent from the §Open-owner-decisions list, and v2's Q-numbers are offset vs the evidence items. | Append the true verbatim source (MC trail extract or chat quote) to the evidence file, or re-mark Q5 as unbacked; add the arm-a-fairness ruling row; align Q-numbering. |
| F8 | P2 | §Oracle, §Scheduling (`tests.lock`, freeze SHA) | Freeze integrity is anchored wholly inside producer reach: sealed files local, `tests.lock` and the results/ freeze-SHA live in a force-pushable repo, the corroborating manifest is also local. The fleet has ONE ratified spec-immutability mechanism (sealed-tests + admission gate + knut seal, MC 11509 D2) — v2 neither routes through it nor names it as rejected (doctrine: name rejected alternatives, strengthen the existing mechanism). | Record the freeze commit SHA on the MC 13487 card trail (append-only) and/or route the seal through knut; cite D2 and say why the admission-gate path does/doesn't fit a research bench. |
| F9 | P2 | §Scheduling `harness/`, reuse-first | Reuse-first silence: v2 authors a new runner while fleet bench machinery exists — `agent-town/infra/eval/effort-ab/` (run.py/grade.py paired-A/B runner+grader; VERIFIED present this session), the konstant A/B loop (E7 retro; MC 13436 fleet record), and the live DeepSWE harnesses named in the owner's Q7 verbatim. §External-evidence adopts E7's recommendations yet the doc names zero reuse/reject. | Add a reuse/reject table: one row per mechanism — reused, wired, or rejected-with-reason. |
| F10 | P2 | T10, §Metrics `pass^2`, §Run-log schema | `pass^2` is misnamed AND self-contradictory: formula = "first pass AND re-run pass", but per §Design+stats re-runs exist ONLY for FAIL runs, so the conjunction is definitionally never true; the schema example row shows `first_pass:false, pass_hat2:true`, contradicting the formula. And the E7 quote it claims to honor (VERIFIED at 01-research.md L77–79) defines pass^k = "ALL k independent runs succeed" — not a conditional re-run; the "we compromise at n=6+1 rerun" line does not meet it. | Either define k independent trials per run (cost it), or rename to `rerun_consistency` and state that E7's pass^k requirement is NOT met at this budget. |
| F11 | P2 | §Design+stats | Power statement quotes best-case thresholds ("6/6", "≥10/12") that presume ZERO ties; ties shrink the sign-test denominator: at D=8 all-8 is needed (p=0.0078; 7/8→p=0.070, re-computed this session), and at ~50/50 pass rates expected D≈6 of 12. The sweep math (6/6→p=0.031; 10/12→0.039; 9/12→0.146) I re-verified EXACT — it's honest, but only for a tieless run. | Add the expected-D caveat row beside the honest-small-n math. |
| F12 | P2 | T5 | "ADD tasks specify features ABSENT from upstream history" has no operative check — negative claim, instrument unnamed (citation-discipline: run the instrument that would show presence). | Operative at freeze: grep each spec's feature terms against the pinned bostadsratt HEAD; paste the zero-hit output into the freeze evidence file. |
| F13 | P2 | §Oracle (E2 adoption) | E2 adoption overclaims: SWE-bench Verified's screening = independent annotators per sample; v2 has NO screening leg on the sealed suites (single test-child authors both spec-side intent tests; nothing asks "could the suite stay green while everything is broken?"). | Add a screening leg (independent reviewer child, or owner plain-language sign-off) + planted-red per suite: a deliberately broken reference implementation MUST fail the sealed suite, red output pasted before freeze (seal-the-harness rule, test-quality-audit). |
| F14 | P2 | §Run-log schema example | The example row is the build template the harness will implement and it contradicts §Metrics: `t_first_pass:null` with `final_pass:true` (the final green run IS the first green run when first_pass=0) — and `pass_hat2:true` per F10. | Fix the example to a self-consistent row. |

## Noted-noted (never gate)

- N1 T3: anonymization mechanics unspecified (who strips GPU/order markers from candidate trees before B3 sees them; how a reviewer verifies it happened).
- N2 T4: "serving-config hash" undefined — hash of which files/config?
- N3 T8: file-level pairwise diff overstates diversity for divergent scaffolds; fine as a coarse record.
- N4 Feasibility: ~32+ primary runs × multi-hour agents on a lane shared with two bench campaigns inside 1 month is tight; Q8 early-close mitigates, and CYCLES shows lane running 4→9/16.
- N5 human_minutes: owner's weekly-confirmation minutes are not counted; doc is upfront — consistent with Q8's wording ("you confirm weekly").
- N6 Fleet prior, informative for the read-out (not a defect): MC 13436 kb row — konstant ON-arm showed NO measured uplift vs vanilla at ~11.6× wall / ~7.1× tokens; a null result here is consistent with fleet history and must be reported as underpowered-to-detect + direction, never as equivalence (doc already says this).
- N7 E-rows' USE is good: E1/E4/E5 carry correct non-over-read notes; E8 absence claim names its instrument and blind spots; §Not-recommended is a clean estimand-protection list.
- N8 Pilot exclusion + fresh sandboxes + counterbalanced order: sound.

## What I re-instrumented vs accepted (truth-audit rule)

Re-ran the instruments myself this session: sign-test p-values (exact binomial recompute — all quoted
numbers exact); E7 pass^k/Held-out/quote lines (re-read 01-research.md L74–108); E6 fleet-record
(kb_recall hit id 23f3d2e0… matches the quoted text, blessed 2026-12-13); §External-evidence byte-identity
v1↔v2 (diff → identical, 65 lines both); Q5 quote presence (grep whole out dir + audit dir — present only
inside v2); v1 SUPERSEDED banner (present, line 1); infra/eval/effort-ab existence (ls).
Accepted on the producer/parent runs: llama-swap loaded-state probe (evidence-C3 carries the curl output;
I hold no vm100 access grant in this brief), external fetch-and-quote mechanics (per the gate brief,
verified by producer + parent), bostadsratt public status [GIVEN], the DeepSWE harnesses' physical location
(grep of agent-town trunk found no code path — the owner's Q7 verbatim is my evidence the sessions exist).

## Verdict rationale

The protocol executed decides the bundle question with honest caveats — RECONSIDER is not warranted (the
owner proposed the bundle himself; §Hypotheses, pairing, and stats hold up under the re-instrumentation).
SHIP is not warranted while F2/F3/F4/F6 can enter the PRIMARY endpoint and F7 lacks its authority artifact.
All fourteen rows are wording/rule/mechanism changes that keep the estimand identical → v3 revision, then
re-gate. FIX.

# CONFIDENCE: 0.75
# JUDGED: 4c663dced10e33c3f0116f8721bc3fcb5849ad129245a6d3ddbaaf9080439e3b
# VERDICT: FIX
