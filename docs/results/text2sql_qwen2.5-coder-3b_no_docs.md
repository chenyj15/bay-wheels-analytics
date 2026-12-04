# Text-to-SQL evaluation: ollama/qwen2.5-coder:3b, no_docs

40 questions. Scoring rules: src/bwa/assistant/evaluate.py.

| metric | value |
|---|---|
| execution accuracy (strict) | 40.0% |
| execution accuracy (lenient) | 42.5% |
| strict, easy | 60.0% |
| strict, medium | 37.5% |
| strict, hard | 11.1% |
| query executed | 70.0% |
| fixed by the repair round | 3 |
| median latency | 2.34 s |

| id | difficulty | strict | lenient | attempts | error |
|---|---|---|---|---|---|
| e01 | easy | no | no | 1 |  |
| e02 | easy | yes | yes | 1 |  |
| e03 | easy | yes | yes | 1 |  |
| e04 | easy | yes | yes | 1 |  |
| e05 | easy | yes | yes | 1 |  |
| e06 | easy | yes | yes | 1 |  |
| e07 | easy | yes | yes | 1 |  |
| e08 | easy | no | no | 1 |  |
| e09 | easy | no | no | 1 |  |
| e10 | easy | yes | yes | 1 |  |
| e11 | easy | no | no | 1 |  |
| e12 | easy | yes | yes | 1 |  |
| e13 | easy | yes | yes | 2 |  |
| e14 | easy | no | no | 1 |  |
| e15 | easy | no | no | 1 |  |
| m01 | medium | no | no | 2 | BinderException: Binder Error: No function matches the given name and argument t |
| m02 | medium | no | no | 2 | BinderException: Binder Error: Referenced column "day_type" not found in FROM cl |
| m03 | medium | no | no | 2 | BinderException: Binder Error: Referenced column "hour" not found in FROM clause |
| m04 | medium | yes | yes | 1 |  |
| m05 | medium | no | no | 2 | BinderException: Binder Error: Table "f" does not have a column named "net_flow" |
| m06 | medium | no | no | 1 |  |
| m07 | medium | yes | yes | 1 |  |
| m08 | medium | yes | yes | 1 |  |
| m09 | medium | no | no | 2 |  |
| m10 | medium | no | no | 1 |  |
| m11 | medium | yes | yes | 2 |  |
| m12 | medium | yes | yes | 1 |  |
| m13 | medium | no | no | 1 |  |
| m14 | medium | no | no | 2 | BinderException: Binder Error: Table "d" does not have a column named "hour" / C |
| m15 | medium | yes | yes | 2 |  |
| m16 | medium | no | yes | 1 |  |
| h01 | hard | no | no | 2 | BinderException: Binder Error: No function matches the given name and argument t |
| h02 | hard | yes | yes | 1 |  |
| h03 | hard | no | no | 2 | BinderException: Binder Error: WHERE clause cannot contain aggregates! / LINE 1: |
| h04 | hard | no | no | 2 | BinderException: Binder Error: Referenced column "day_type" not found in FROM cl |
| h05 | hard | no | no | 2 | BinderException: Binder Error: Referenced column "capacity" not found in FROM cl |
| h06 | hard | no | no | 2 | BinderException: Binder Error: Table "d" does not have a column named "hour" / C |
| h07 | hard | no | no | 2 | BinderException: Binder Error: Referenced table "s" not found! / Candidate table |
| h08 | hard | no | no | 2 | BinderException: Binder Error: Referenced table "r" not found! / Candidate table |
| h09 | hard | no | no | 1 |  |
