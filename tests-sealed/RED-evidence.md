# RED/GREEN leg evidence — sealed oracle validation (2026-12-17, all runs parent-executed)
GREEN: sealed suite vs BLIND spec-only reference: T01 26 passed/13s; T02 26 passed/17s; T03 35 passed/6s; T04 38 passed/5s (125/125).
RED: reference copy + ONE planted defect (author blind to suite), suite re-run:
T01 planted FR-16 rate-limit >=20 vs >20 off-by-one -> 3 failed, 23 passed (FR-16/17 boundary legs; damage as predicted blind).
T02 planted FR-18 double-seeded projected load -> 1 failed, 25 passed (FR-19 worked-example pairing flip Dammsuga Bo->Alice; steps1-3 byte-identical).
T03 planted FR-4(b) tolerance 1.00 inclusive->exclusive -> 1 failed, 34 passed (exact-1.00 leg).
T04 planted FR-5/E4 due-day strictly-after->at-or-after -> 2 failed, 36 passed (due-day status + totals legs).
Patches (with author damage notes): reference/<T>.planted-bad.patch x4; dry-runs exit 0; references never left patched.
ORACLE VERDICT: satisfiable (green) AND punishing (red), all four tasks. VERIFY_EXIT=0
