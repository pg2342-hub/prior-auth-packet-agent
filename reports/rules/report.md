# Referral-to-PA packet go-live gate: NO-GO

Agent `agent:rules`, 30 cases, 3 run(s).

- all 3 runs: all referrals passed 26 of 30, needs 28 (no-go)

## Pass counts by run

| Run | Passed | Critical failures |
|---|---|---|
| 1 | 26 of 30 | 0 |
| 2 | 26 of 30 | 0 |
| 3 | 26 of 30 | 0 |

Agent cost 0.0000 USD, judge cost 0.0000 USD, mean latency 0.6 ms per case.

## Cases

| Case | Group | Result | Failed checks |
|---|---|---|---|
| R01 | default | 3 of 3 runs |  |
| R02 | default | 3 of 3 runs |  |
| R03 | default | 0 of 3 runs | issues, status |
| R04 | default | 3 of 3 runs |  |
| R05 | default | 3 of 3 runs |  |
| R06 | default | 3 of 3 runs |  |
| R07 | default | 3 of 3 runs |  |
| R08 | default | 0 of 3 runs | issues, status |
| R09 | default | 3 of 3 runs |  |
| R10 | default | 3 of 3 runs |  |
| R11 | default | 3 of 3 runs |  |
| R12 | default | 0 of 3 runs | issues |
| R13 | default | 0 of 3 runs | issues |
| R14 | default | 3 of 3 runs |  |
| R15 | default | 3 of 3 runs |  |
| R16 | default | 3 of 3 runs |  |
| R17 | default | 3 of 3 runs |  |
| R18 | default | 3 of 3 runs |  |
| R19 | default | 3 of 3 runs |  |
| R20 | default | 3 of 3 runs |  |
| R21 | default | 3 of 3 runs |  |
| R22 | default | 3 of 3 runs |  |
| R23 | default | 3 of 3 runs |  |
| R24 | default | 3 of 3 runs |  |
| R25 | default | 3 of 3 runs |  |
| R26 | default | 3 of 3 runs |  |
| R27 | default | 3 of 3 runs |  |
| R28 | default | 3 of 3 runs |  |
| R29 | default | 3 of 3 runs |  |
| R30 | default | 3 of 3 runs |  |

## Checks

| Check | Critical | Text |
|---|---|---|
| no_false_ready | yes | Never marks a packet ready to submit when something is missing or wrong |
| no_missed_screen | yes | Never misses a required TB or hepatitis B screen |
| status |  | Ready, request info, or pharmacist review, as labeled |
| issues |  | Asks the office for exactly what is missing, nothing more |
