# DONE.md — evidence rows for every executed run (campaign closed 2026-12-20)

One row per executed run; evidence files are published under `evidence/` (sealed classifications +
counts). Private raw pytest transcripts stay bench-local (`runs/.../private/`). All B runs carry
a selection log (enum integrated|discarded x6). Seal: tests.lock @ 156bf11a; suites in tests-sealed/.

| run_id | type | arm | sealed runs | final | fix rounds | tokens | wall_s | evidence |
|---|---|---|---|---|---|---|---|---|
| T01-A-p1 | pilot | A | 1 | green | 0 | 484561767.39630747 | 4124 | `evidence/T01-A/report-t1.json` (green, fail=0/26) |
| T01-B-p1 | pilot | B | 1 | green | 0 | 206726 | 6776 | `evidence/T01-B/report-t1.json` (green, fail=0/26) |
| T02-A-p1 | pilot | A | 1 | green | 0 | 0 | 2826 | `evidence/T02-A/report-t1.json` (green, fail=0/26) |
| T02-B-p1 | pilot | B | 1 | green | 0 | 225432 | 3128 | `evidence/T02-B/report-t1.json` (green, fail=0/26) |
| T03-B-p1 | pilot | B | 2 | green | 1 | 236622 | 8278 | `evidence/T03-B/report-t1.json` (arm_fail, fail=1/35); `evidence/T03-B/report-t2.json` (green, fail=0/35) |
| T03-A-p1 | pilot | A | 2 | green | 1 | 0 | 13170 | `evidence/T03-A/report-t1.json` (arm_fail, fail=1/35); `evidence/T03-A/report-t2.json` (green, fail=0/35) |
| T04-A-p1 | pilot | A | 1 | green | 0 | 0 | 3460 | `evidence/T04-A/report-t1.json` (green, fail=0/38) |
| T04-B-p1 | pilot | B | 1 | green | 0 | 239376 | 2495 | `evidence/T04-B/report-t1.json` (green, fail=0/38) |
| T09-A-s1 | scale | A | 2 | green | 1 | 0 | 21294 | `evidence/T09-A/report-t1.json` (arm_fail, fail=1/41); `evidence/T09-A/report-t2.json` (green, fail=0/41) |
| T09-B-s1 | scale | B | 3 | green | 2 | 274620 | 20855 | `evidence/T09-B/report-t1.json` (arm_fail, fail=1/41); `evidence/T09-B/report-t2.json` (arm_fail, fail=1/41); `evidence/T09-B/report-t3.json` (green, fail=0/41); `evidence/T09-B/selection-log.json` |
| T10-A-s1 | scale | A | 1 | green | 0 | 0 | 13595 | `evidence/T10-A/report-t1.json` (green, fail=0/37) |
| T11-A-s1 | scale | A | 1 | green | 0 | 0 | 43743 | `evidence/T11-A/report-t1.json` (green, fail=0/36) |
| T05-B-s1 | scale | B | 2 | green | 1 | 413768 | 65057 | `evidence/T05-B/report-t1.json` (arm_fail, fail=0/36); `evidence/T05-B/report-t2.json` (green, fail=0/36); `evidence/T05-B/selection-log.json` |
| T10-B-s1 | scale | B | 1 | green | 0 | 805509 | 81649 | `evidence/T10-B/report-t1.json` (green, fail=0/37); `evidence/T10-B/selection-log.json` |
| T05-A-s1 | scale | A | 1 | green | 0 | 0 | 74624 | `evidence/T05-A/report-t1.json` (green, fail=0/36) |
| T11-B-s1 | scale | B | 1 | green | 0 | 849054 | 65383 | `evidence/T11-B/report-t1.json` (green, fail=0/36); `evidence/T11-B/selection-log.json` |
| T12-A-s1 | scale | A | 1 | green | 0 | 0 | 21946 | `evidence/T12-A/report-t1.json` (green, fail=0/36) |
| T06-A-s1 | scale | A | 2 | green | 1 | 0 | 26078 | `evidence/T06-A/report-t1.json` (arm_fail, fail=1/38); `evidence/T06-A/report-t2.json` (green, fail=0/38) |
| T07-A-s1 | scale | A | 1 | green | 0 | 0 | 16985 | `evidence/T07-A/report-t1.json` (green, fail=0/31) |
| T13-A-s1 | scale | A | 3 | green | 2 | 0 | 18884 | `evidence/T13-A/report-t1.json` (arm_fail, fail=1/36); `evidence/T13-A/report-t2.json` (arm_fail, fail=1/36); `evidence/T13-A/report-t3.json` (green, fail=0/36) |
| T06-B-s1 | scale | B | 2 | green | 1 | 830032 | 30314 | `evidence/T06-B/report-t1.json` (arm_fail, fail=1/38); `evidence/T06-B/report-t2.json` (green, fail=0/38); `evidence/T06-B/selection-log.json` |
| T12-B-s1 | scale | B | 1 | green | 0 | 888232 | 32183 | `evidence/T12-B/report-t1.json` (green, fail=0/36); `evidence/T12-B/selection-log.json` |
| T08-A-s1 | scale | A | 1 | green | 0 | 0 | 24523 | `evidence/T08-A/report-t1.json` (green, fail=0/35) |
| T14-A-s1 | scale | A | 1 | green | 0 | 0 | 24840 | `evidence/T14-A/report-t1.json` (green, fail=0/42) |
| T07-B-s1 | scale | B | 1 | green | 0 | 432001 | 20807 | `evidence/T07-B/report-t1.json` (green, fail=0/31); `evidence/T07-B/selection-log.json` |
| T14-B-s1 | scale | B | 1 | green | 0 | 857597 | 26654 | `evidence/T14-B/report-t1.json` (green, fail=0/42); `evidence/T14-B/selection-log.json` |
| T15-A-s1 | scale | A | 2 | green | 1 | 0 | 16652 | `evidence/T15-A/report-t1.json` (arm_fail, fail=2/33); `evidence/T15-A/report-t2.json` (green, fail=0/33) |
| T16-A-s1 | scale | A | 1 | green | 0 | 0 | 17175 | `evidence/T16-A/report-t1.json` (green, fail=0/35) |
| T08-B-s1 | scale | B | 1 | green | 0 | 396479 | 38681 | `evidence/T08-B/report-t1.json` (green, fail=0/35) |
| T15-B-s1 | scale | B | 2 | green | 1 | 368185 | 17083 | `evidence/T15-B/report-t1.json` (arm_fail, fail=3/33); `evidence/T15-B/report-t2.json` (green, fail=0/33); `evidence/T15-B/selection-log.json` |
| T16-B-s1 | scale | B | 1 | green | 0 | 482273 | 23432 | `evidence/T16-B/report-t1.json` (green, fail=0/35); `evidence/T16-B/selection-log.json` |
| T13-B-s1 | scale | B | 1 | green | 0 | 755009 | 44564 | `evidence/T13-B/report-t1.json` (green, fail=0/36); `evidence/T13-B/selection-log.json` |
