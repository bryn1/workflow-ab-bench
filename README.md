# workflow-ab-bench — plan-first vs code-first workflow A/B

Fleet experiment (MC workspace `workflow-ab-bench`, card 13487; owner task 2026-12-16).
Question: is the plan→architect phase BEFORE code necessary, or does a code-first workflow
(6 parallel coder candidates on two GPU hosts, architecture decided during post-code
refactor) keep reliability while cutting cost/time? Arm A = the current workflow exactly
(single coder after plan→architect→DA-gate); Arm B = proposed code-first 3+3 candidates
(`qwen4-35b-a3b` on vm100 3090 via llama-swap :8090 + `qwen3.8-flash-next` on Lane E),
post-code analysis/selection/refactor. Oracle: sealed acceptance tests written blind,
hash-pinned; paired per-task sign test; pilot 4 tasks then 6+6 paired tasks; max 1 month.

Publication rules (owner ruling 2026-12-16, verbatim option: "public now, sealed tests
published post-campaign"): task specs + clarifications are public from the freeze commit;
sealed test FILE CONTENTS stay local until the campaign ends — only their SHA-256 hashes
(`tests.lock`) are committed here at freeze. The harness refuses any run whose test hashes
do not match the lock.

Layout: `harness/` runner + arm configs; `tasks/<id>/` spec+clarifications (frozen);
`tests.lock` per-task test hashes (no contents until close); `runs/<run_id>/` raw logs;
`results/runlog.jsonl` + analysis. The add-target repo (bryn1/bostadsratt) is cloned only
into the local sandbox — its modified trees are not published during the campaign.

Protocol of record: owner-ratified v2, devils-advocate gated
(repo_analasys/.audits/202612160840-5d053249/out/ — published here after gate).
