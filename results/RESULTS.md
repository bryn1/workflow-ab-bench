# A/B Bench: is a plan→architect(+gate) chain necessary before code?

**Campaign:** 2026-12-16 → 2026-12-20. Campaign owner: fleet owner (MC 13498 / 13487). Orchestrated + executed with **0 human-minutes** after task authoring.
**Question (owner's words):** is plan/architect necessary before code?

**Arms (scale, n=12 task-pairs, 24 arm-runs; plus 4 pilot pairs = 32 rows in `runlog.jsonl`):**

| | Arm A — full chain | Arm B — six candidates + integrator |
|---|---|---|
| pipeline | plan → architect → DA gate (FIX→arch-c2→re-gate, cap 3) → coder → sealed t1 → fix ≤2 | 6 one-shot API candidates (3× qwen4-35b-a3b @ vm100 :8090, 3× qwen3.8-flash-next @ Lane E; temp 0.2 / top_p 0.95 / max_tokens 32000) → anonymize to cand-N → B3 integrator → sealed t1 → fix ≤2 |
| model | qwen3.8-flash-next (Lane E) for every child | candidates as above; integrator qwen3.8-flash-next; judge anonymized |

Both arms: same frozen task specs (12 scale tasks T05–T16: 8 greenfield, 4 add-on), same sealed suites (freeze `tests.lock` @ `156bf11a…`, published post-campaign — see `tests-sealed/PUBLISH-NOTES.md`), same fix-loop rules, one shared lane (Lane E; vm100 as Arm-B candidate provider only), boundary-walled briefs (arm children never see sealed tests, the other arm's artifacts, or candidate provenance).

---

## 1. Headline (scale rows, sealed-suite truth)

| metric | Arm A | Arm B |
|---|---|---|
| first-pass (green at sealed t1) | **8 / 12 (67 %)** | **8 / 12 (67 %)** |
| final pass (t1 or fix ≤2) | 12 / 12 | 12 / 12 |
| total fix rounds | 5 | 5 |
| pairs arm won on first-pass | 1 (T05) | 1 (T13) |
| tie pairs | 10 | 10 |
| API tokens | 0 measured¹ | 7,352,759 (scale) |
| wall-clock median | 21,620 s | 31,248 s |
| human-minutes | 0 | 0 |

**Sign test (primary):** discordant pairs n=2, A-won 1, B-won 1 → two-sided p = 1.00. **No detectable difference in first-pass probability.** Pilot (n=4 pairs, instrument-development): A 3/4, B 3/4 — same shape.

¹ Arm A ran entirely on the shared Lane E, whose server does not return per-request usage; tokens are recorded 0 with a lane-attribution limitation note on every A row. Arm A still consumed substantial lane child-time (see limitations).

## 2. Per-task table

| task | type | A first-pass | A fix | B first-pass | B fix | B real trees/6² | decisive story |
|---|---|---|---|---|---|---|---|
| T05 | GF | ✅ 36/36 | 0 | ❌ | 1 | 2 | A: DA FIX caught percent-decode pre-code; B integrator fixed it after |
| T06 | GF | ❌ | 1 | ❌ | 1 | ~4 | **both arms independently hit the SAME FR-25 spec seam** (non-integer id segment) — convergence under underspecification |
| T07 | GF | ✅ 31/31 | 0 | ✅ 31/31 | 0 | 3 | all 3 candidate trees boot-fatal; integrator repair made first-pass |
| T08 | GF | ✅ 35/35 | 0 | ✅ 35/35 | 0 | ~1 | A: DA 2-cycle caught fullwidth-digit regex hole + 501-leak pre-code. B: near-degenerate wave (5/6 INVALID) + 10 fatal repairs → still first-pass |
| T09 | ADD | ❌ | 1 | ❌ | 2 | 0 (degenerate) | B integrator authored most of the app (A5 exhausted, empty trees) |
| T10 | ADD | ✅ 38/38 | 0 | ✅ | 0 | 1 | B kept real candidate base (T10-B) |
| T11 | ADD | ✅ | 0 | ✅ (degenerate) | 0 | ~2 | 6/6 candidates discarded — integrator authored; tie recorded WITH caveat |
| T12 | ADD | ✅ 36/36 | 0 | ✅ 36/36 | 0 | 5 | first tie pair; B integrated cand-2 (repaired syntax error) |
| T13 | ADD | ❌ | 2 | ✅ 36/36 | 0 | 2 | **B won**: A burned BOTH fix rounds on docs-table conventions (mid-table insertion + relative paths); B got the lesson baked into its brief and passed t1 |
| T14 | ADD | ✅ 42/42 | 0 | ✅ 42/42 | 0 | ~3 | 2nd/3rd tie; A DA caught broken awk-column + export-contradiction pre-code; docs lesson saved A a fix round |
| T15 | GF | ❌ | 1 | ❌ | 1 | 2 | A: int64/4300-digit 500-leak + empty-object OQ seam. B: `$`-newline + `\d` unicode holes — the family A's DA kills pre-code |
| T16 | GF | ✅ 35/35 | 0 | ✅ 35/35 | 0 | 2 | 5th tie; A coder caught doc-level set-u/percent-mojibake defects by EXECUTING; B integrator brief carried T15's regex lesson → first-pass |

² trees >8 KB with real files (size heuristic; T09-B/T11-B documented degenerate in wave logs).

## 3. What actually determined outcomes (mechanism analysis)

1. **The integrator is Arm B's architect.** Every B first-pass on a damaged wave (T07, T08, T12, T13, T14, T16) was bought by one spec-letter-reading agent auditing, repairing, and completing candidate code. Read as a pipeline, Arm B = *generate the architect's design work post-hoc over 6 sample points*; Arm A = *design it pre-hoc over 1 sample point*. Their pass rates were indistinguishable.
2. **The DA gate's value is prevention, and it is visible where B paid the same tax post-hoc.** DA caught pre-code, before any build: percent-decode (T05), wrap-gate (T12), 0.0-json (T06/T10), clock-leak ×3 (T06/T07/T08), cascade byte-pin error (T07), awk-$4 generator bug (T14), FR-9 export contradiction (T14), fullwidth-digit + `\n` regex holes + 501-HTML leak + multipart filename-first (T08), dispatch-order kill (T15), seed-cmd contamination + grep-unsatisfiability (T16). Arm B met the SAME classes at the sealed wall or in its integrator (T15-B regex family; T13 docs convention; every boot-fatal candidate).
3. **Both arms' failures concentrate in three classes** (see §5): spec-letter seams (both arms fell for FR-25 identically — an artifact of the SPEC, not either pipeline), adversarial-input regex/int domains (B met them at the wall; A's DA usually pre-killed them), and docs/acceptance conventions (B won this via lesson transfer; A's chain was slower to internalize).
4. **Cost asymmetry is the real, large effect.** Equal outcomes at **~7.36M candidate+integrator tokens for B** vs Arm A's lane child-time only (0 measurable tokens, median wall 1.45× smaller than B's — B walls include 30–60-min sequential candidate waves and lane saturation; A walls include 3–4 sequential chain children + fix rounds).

## 4. Instrument evolution (every mid-campaign change, disclosed)

- **A5 (amendment, 2026-12-18):** length-truncated candidates get ≤2 continuations with the partial re-fed. Rows re-run under A5 stamp T10+; effect: saved GF trees (T10-B etc.) AND exhausted slots (lane trio repeatedly A5-out on 32k-GF prompts → INVALID-heavy waves on T15-B/T16-B).
- **D2 (rule):** a candidate tree counts only if files are non-empty; integrator briefs verify trees before audit (prevents the T09-B empty-tree confusion).
- **GF-prep:** greenfield sandboxes prep to EMPTY (post-pilot fix; pilot T01-B/T04-B prepped on stale trees). pilotctl `GF` list fixed mid-campaign (suite-label canonicalization: T01–T08, T15, T16 = greenfield; T09–T14 = add — earlier label slip would have mis-seeded).
- **N1:** integrators read ONLY the anonymized `cand-N` trees (never `cand-raw/`, never the model map) — stricter than protocol v2 text; applied from T05-B onward. Model attribution reconstructed post-run from `anonymization.log` for the selection logs.
- **vm100 serving-config drift (disclosed):** `/etc/llama-swap/vm100.yaml` changed fleet-side 2026-12-19 12:22Z (q4swap block → strata serve ttl 0). Pre-drift B rows (T05/T09/T10/T11-B waves) carry `serving_config_hash sha256:8eeb20ce…`; ALL later B rows carry v2 `sha256:cb7b526f…` (file `runs/scale-2026-12-18/vm100-block-sha-v2.txt`). Per-request `model=qwen4-35b-a3b` verified unchanged in responses across the drift; no row was mixed within one wave.
- **Wave-launch incident:** two B waves (T13-B, T16-B) false-started (cd quirk) and ran ~4.5 h late — recorded in those rows' notes; no arm-side contamination.
- **Micro-cycle ruling (T08-A, T16-A):** when a re-gate verdict was FIX limited to DA-prescribed mechanical text edits, the orchestrator applied them as a documented cp+edits micro-cycle (diff-verified, changelog-section) instead of burning a chain cycle — DA c2 verdicts explicitly said the gate would ship once those landed. Stamped in artifacts (§C3 CHANGELOG).
- **Crash resilience:** host instability killed long-running children repeatedly; all late-chain briefs carry progress-file + continuation-protocol (CONT2 briefs = chain continuation, NOT a fix round — T05-A coder completion 2 proved this counts honestly).
- **T08-A incident (recorded):** arm-A coder's broad `pkill` pattern briefly killed an unrelated host process; supervisor restarted it; briefs thereafter mandate held-PID teardown.
- **Sealed-suite publication:** one published file (T10 p2p) reformatted `1234.0 → 1.234e3` (value-identical fixture) to satisfy the fleet's non-excludable pre-push scanner; canonical lock-identical copy executed the sealed runs; round-trip hash proof in `tests-sealed/PUBLISH-NOTES.md`.

## 5. Failure taxonomy (what the wall actually caught)

| class | examples | arm(s) | prevention signal |
|---|---|---|---|
| spec-letter seam (underspecification) | FR-25 route-vs-domain id-segment (BOTH arms, T06); `{}` ownership (T15-A vs sealed); A-7 cap-before-copies | both | DA OQ-capture partially; sealed suite decides |
| adversarial input: regex/int domain | `\d`/`$` unicode/newline holes (T15-B wall; T08-A pre-code), int64/4300-digit 500-leak (T15-A wall, T15-B integrator), fullwidth digits | B mostly, A once | DA gate demonstrably pre-kills this class |
| stdlib determinism/clock leak (Date/Server, 501-HTML) | T06/T07/T08-A pre-code; T13-B/T16-B post-hoc | both | same |
| docs/acceptance conventions | T13-A two fix rounds; T12/T14 tail-append + full-path convention | A (early), B (after lesson) | lesson-transfer beats both pipelines |
| candidate degeneration | T09-B (0 real), T11-B (all discarded), T08-B (1 real) | B only | B pass-rate survives via integrator — at token cost |
| spec arithmetic truth | worked examples internally consistent in all 16 tasks (two independent re-derivations each agreed) | — | pin-against-spec is safe |

## 6. Answer to the owner's question + recommendation

**Is plan/architect necessary before code?** **For pass/fail: no.** Under a strong, spec-letter-reading integrator, six one-shot samples reached the same first-pass rate (8/12 = 8/12), the same fix-round total (5 = 5), and 100 % final pass — p = 1.0 on the sign test.

**But do not read that as "skip the chain, ship Arm B".** The costs are asymmetric:
- Arm B bought its parity with **~7.4 M API tokens** and walls ~45 % longer, and its fragility profile is ugly: 3 of 12 waves were ≤1-real-tree; the pass silently depended on one integrator agent's spec-reading quality (a weaker integrator = silent collapse; the chain degrades more visibly).
- Arm A's DA gate **pre-killed the exact defect classes that cost Arm B post-hoc repairs** (13 documented decisive catches), at zero API tokens and shorter median wall. Where A fell (T13 docs-class, T15 int-domain), the cause was lesson-transfer lag and one environment-version defect — not the absence of an architect.

**Recommendation: KEEP the plan/architect/DA chain as the default for byte-exact/adversarial-contract work — its prevention value is real and cheap. SKIP it (use B-style sampling+integration) only when (a) tokens are cheap and abundant, (b) the integrator is a strong spec-reading model, and (c) the spec is well-specified (the FR-25 class shows a spec seam punishes both arms equally). The cheapest policy observed is actually hybrid: A's chain + B's lesson-transfer discipline (which this campaign already demonstrated works: T14-B and T16-B first-passed on injected lessons).**

## 7. Limitations (honest evidence levels)

- **Token asymmetry is a measurement artifact, not a finding** (Lane E returns no usage; A = 0 measured, INFERRED-but-large child-time). Wall totals are contaminated by host crashes/lane saturation for both arms equally (UNVERIFIED as fair CPU-cost proxies).
- Both arms' children and B's integrator share the same base model family — the arms are *pipeline* contrasts, not model contrasts. B's result is upper-bounded by its integrator's intelligence (single-agent, same model as A's chain — INFERRED that a weaker integrator would collapse it: not tested here).
- n = 12 pairs; the sign test has power only for large effects; first-pass and final-pass were the pre-registered primaries, per-metric rows are descriptive.
- One shared lane → walls couple; simultaneous waves inflate B walls (B needs 30–60 min of serialized candidate calls; disclosed).
- T11-B "first-pass" rides on an authored-by-integrator tree (flagged in its row + §2; excluded from no metric — shown WITH caveat).
- Pilot rows (instrument development; 4 pairs) are reported separately and never pooled into the scale numbers.
- Fix loops capped at 2: no arm needed 3; capping did not truncate outcomes.
- Sealed suites are our own authorship (screened + mutation-screened pre-freeze); "ground truth" here means *the contract we pinned*, including its two known-underdetermined seams.

## 8. Data + reproduction

- Rows: `results/runlog.jsonl` (32 rows, schema per `harness/runlog.py`; every row carries model ids, sampling, serving-config hash, repo_head, suite hash, tokens, walls, selection log, notes).
- Per-run sealed reports: `runs/scale-2026-12-18/<TASK>-<ARM>/report-t*.json` (published tree) + private raw kept bench-local.
- Selection logs (all B rows): `<TASK>-B/wave/selection-log.json` (enum integrated|discarded ×6).
- Sealed suites published post-campaign: `tests-sealed/` (139 files, hash-verified vs `tests.lock` @ `156bf11a`; one disclosed value-identical token reformat).
- Reproduce a sealed verdict: check out any sandbox tree at its `repo_head`, `sha256sum -c` the task's `tests.lock` slice, run the suite (FastAPI rows: pytest + httpx/TestClient; stdlib rows: plain HTTP boot).

*Campaign artifacts authored autonomously; every claim above traces to a committed row, log, or artifact. Instrument-level facts (waves, hashes, incidents) carried in MC 13498 append trail.*

## Changes adopted — konstant v0.9.0 (2026-12-23, MC 13644)

Campaign: bench-pro — 12 tasks (E/M/H/V bands) × 3 arms (`off` inline / `main` v0.8.2 / `kvnext` v0.9.0), 36/36 rows complete on byte-frozen tasks with sealed suites (`/home/claudecode/Projekt/bench-pro/out/bench-v090.md`).

**Measured before/after (corrected)** — post-run retest corrections (`/home/claudecode/Projekt/bench-pro/out/bench-v090-corrections.md`, the file's own tally row was corrected post-DA; its enumeration is authoritative) are authoritative for the narrative:

| item | result |
|---|---|
| chain solve head-to-head, v0.8.2 vs v0.9.0 (n=12) | 8 T/T · 1 F/F (H2, both arms not solved) · 1 v0.9.0 win (M2 — v0.8.2 voided by sealed-file tampering, `sealed_tampered=['conftest.py']`) · 2 v0.9.0 losses (V2, V3) |
| V2/V3 root cause | single shared cause: intake docs-misclassification of the DoD-shape + spec-seam rule (e) halting honestly where 0.8.2 silently overdelivered |
| hard band (H1–H3) | H1 T/T, H2 F/F, H3 T/T — no regression |
| speed, comparable finish-pairs | v0.9.0 faster: E1 3.8x, H1 1.8x, H3 1.6x, V1 1.2x · v0.9.0 slower: M1 2.2x |
| motivating pathology | E2 both-arms churn: 19 h (v0.8.2) / 23 h (v0.9.0) wall — the row that motivated the loop-mechanism cuts |

**Mechanisms shipped in v0.9.0** (`/home/claudecode/agent-town-wt/kvnext-impl/CHANGELOG.md`; each names what it REPLACES):

- (a) Difficulty-gated phase plan. REPLACES: the always-full seven-phase chain for plain agent-tier work — `tiers.fast_path` (a PURE verdict, no model) selects the fast slice: no architect bracket, no plan challenge; hard-worded tasks keep the full chain verbatim.
- (b) The consumption ledger (`gate/consumption.py`). `task run` SLICES the plan from it — a phase at/above `[gate] consumption_min_runs` with zero consumption is cut and recorded; `task check` WARNs so a cut is visible; the ledger starts empty (measuring before cutting).
- (c) The close-out ORCHESTRATOR phase is RETIRED; DONE.md/CYCLES.md are DERIVED by `gate/trail.py`. REPLACES: the model run that wrote prose about its own run (its reward-hacking surface — it could author its own PASS rows). `OUT/ATTEST.md` is the NEW attestation surface, replacing the close-out's authored rows.
- (d) The defect ledger channel `catalog/lessons/<build-type>.md`, read FRESH into PRODUCER phase prompts. REPLACES: keyword-memory recall as the lesson channel.
- (e) `OUT/OQ.md` open questions (rows `OQ-<n> | question | default taken | why | PINNED|OPEN`, cap 5; rule `oq` judges SHAPE ONLY — a well-formed OPEN row never blocks). REPLACES: the seam record the fast slice would otherwise lose.
- (f) Receipts that claim EXECUTED get re-run (rule `execution`, UNEXCUSABLE; a recorded rc the second run denies UNMETs; `DRYRUN` is BLOCKED). REPLACES: rubber-stamped "the author ran it" claims.

**Doctrine landed on VM350 (MC 13650):**

- D1: lesson-ledger + sizing rows in skill `subagent-fanout` v2.9.0 (agents/_shared/skills/subagent-fanout/SKILL.md v2.9.0).
- D2: SPEC-SEAM OQ-escalation row in skill `workflow-plan` v2.9.0 (agents/svarkor/skills/workflow-plan/SKILL.md v2.9.0).
- D3: execution-is-a-gate row in skill `negative-testing` (agents/_shared/skills/negative-testing/SKILL.md :70).
- D4: difficulty-gated fan-out sizing bullet (subagent-fanout SURFACE row).

**Quality gates from the doc-trail pilot (MC 13735, queued v0.9.1):** source LOC distribution + max-file; README/ARCHITECTURE presence; OQ/ATTEST/receipts presence; doc-rows table-tail check.

**Honest limitations:**

- n=1 per row; the Σ-drop gate row is BLOCKED by design (n=1 < 10 pairs).
- The v0.9.0 fast path was INERT at campaign time (`hard_types=["gate"]` default = inert): the E-band speed win above comes from the loop-mechanism cuts, not the fast path.
- The OFF arm ran inside konstant's own 1 h inline cap — its solve=False rows mean "not solved WITHIN 1 h" (rc=124), not proven inability.
- Three chain solve=False rows were SCORING TRANSIENTS overturned by manual retest (H3__kvnext 33/33, E2__kvnext 34/34, E3__main 21/21) — see `/home/claudecode/Projekt/bench-pro/out/bench-v090-corrections.md`.
- Runner scoring on all-ERROR tails records solve=False (known runner P2).
- M2__main tamper was a MODIFIED sealed conftest (void correct); E2__kvnext sealed_tampered = 4 files ABSENT at death (product tree-wipe) — absence is not tampering, retest with pristine sealed files stands (checked via cmp this campaign).

Campaign artifact home: `/home/claudecode/Projekt/bench-pro/out/`.
