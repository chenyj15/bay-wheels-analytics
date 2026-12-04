# Text-to-SQL evaluation: ollama/qwen2.5-coder:3b, no_fewshot

40 questions. Scoring rules: src/bwa/assistant/evaluate.py.

| metric | value |
|---|---|
| execution accuracy (strict) | 32.5% |
| execution accuracy (lenient) | 37.5% |
| strict, easy | 40.0% |
| strict, medium | 31.2% |
| strict, hard | 22.2% |
| query executed | 70.0% |
| fixed by the repair round | 0 |
| median latency | 3.22 s |

| id | difficulty | strict | lenient | attempts | error |
|---|---|---|---|---|---|
| e01 | easy | no | no | 2 | BinderException: Binder Error: Referenced column "end_date_key" not found in FRO |
| e02 | easy | no | no | 1 |  |
| e03 | easy | yes | yes | 1 |  |
| e04 | easy | yes | yes | 1 |  |
| e05 | easy | yes | yes | 1 |  |
| e06 | easy | yes | yes | 1 |  |
| e07 | easy | yes | yes | 1 |  |
| e08 | easy | no | no | 1 |  |
| e09 | easy | no | no | 1 |  |
| e10 | easy | yes | yes | 1 |  |
| e11 | easy | no | no | 1 |  |
| e12 | easy | no | yes | 1 |  |
| e13 | easy | no | no | 2 | BinderException: Binder Error: Referenced column "region" not found in FROM clau |
| e14 | easy | no | no | 1 |  |
| e15 | easy | no | no | 1 |  |
| m01 | medium | no | no | 2 | BinderException: Binder Error: No function matches the given name and argument t |
| m02 | medium | no | no | 2 | BinderException: Binder Error: Referenced column "day_type" not found in FROM cl |
| m03 | medium | no | no | 2 | BinderException: Binder Error: Referenced column "day_type" not found in FROM cl |
| m04 | medium | yes | yes | 1 |  |
| m05 | medium | no | no | 1 |  |
| m06 | medium | no | no | 2 | BinderException: Binder Error: Referenced column "region" not found in FROM clau |
| m07 | medium | no | no | 1 |  |
| m08 | medium | yes | yes | 1 |  |
| m09 | medium | yes | yes | 1 |  |
| m10 | medium | no | no | 1 |  |
| m11 | medium | no | no | 2 |  |
| m12 | medium | no | no | 2 | BinderException: Binder Error: Referenced column "date_day" not found in FROM cl |
| m13 | medium | yes | yes | 1 |  |
| m14 | medium | no | no | 2 | BinderException: Binder Error: Table "fh" does not have a column named "day_type |
| m15 | medium | yes | yes | 1 |  |
| m16 | medium | no | yes | 1 |  |
| h01 | hard | no | no | 2 | BinderException: Binder Error: column "trips" must appear in the GROUP BY clause |
| h02 | hard | yes | yes | 1 |  |
| h03 | hard | no | no | 1 |  |
| h04 | hard | no | no | 2 |  |
| h05 | hard | no | no | 1 |  |
| h06 | hard | no | no | 2 | BinderException: Binder Error: Table "f" does not have a column named "day_type" |
| h07 | hard | no | no | 2 | BinderException: Binder Error: Referenced column "capacity" not found in FROM cl |
| h08 | hard | no | no | 2 | BinderException: Binder Error: Referenced column "region" not found in FROM clau |
| h09 | hard | yes | yes | 1 |  |
