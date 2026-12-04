# Text-to-SQL evaluation: ollama/qwen2.5-coder:3b, full

40 questions. Scoring rules: src/bwa/assistant/evaluate.py.

| metric | value |
|---|---|
| execution accuracy (strict) | 40.0% |
| execution accuracy (lenient) | 42.5% |
| strict, easy | 53.3% |
| strict, medium | 43.8% |
| strict, hard | 11.1% |
| query executed | 70.0% |
| fixed by the repair round | 2 |
| median latency | 2.67 s |

| id | difficulty | strict | lenient | attempts | error |
|---|---|---|---|---|---|
| e01 | easy | no | no | 1 |  |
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
| e12 | easy | yes | yes | 1 |  |
| e13 | easy | yes | yes | 1 |  |
| e14 | easy | no | no | 1 |  |
| e15 | easy | no | no | 1 |  |
| m01 | medium | no | no | 2 | BinderException: Binder Error: No function matches the given name and argument t |
| m02 | medium | no | no | 2 | BinderException: Binder Error: Referenced column "hour" not found in FROM clause |
| m03 | medium | no | no | 2 | BinderException: Binder Error: Referenced column "hour" not found in FROM clause |
| m04 | medium | yes | yes | 1 |  |
| m05 | medium | yes | yes | 1 |  |
| m06 | medium | no | no | 2 | CatalogException: Catalog Error: Table with name dim_region does not exist! / Di |
| m07 | medium | no | no | 1 |  |
| m08 | medium | yes | yes | 1 |  |
| m09 | medium | yes | yes | 2 |  |
| m10 | medium | no | no | 1 |  |
| m11 | medium | yes | yes | 2 |  |
| m12 | medium | yes | yes | 1 |  |
| m13 | medium | yes | yes | 1 |  |
| m14 | medium | no | no | 2 | BinderException: Binder Error: No function matches the given name and argument t |
| m15 | medium | no | no | 2 | BinderException: Binder Error: Referenced column "date_day" not found in FROM cl |
| m16 | medium | no | yes | 1 |  |
| h01 | hard | no | no | 2 | BinderException: Binder Error: No function matches the given name and argument t |
| h02 | hard | yes | yes | 1 |  |
| h03 | hard | no | no | 2 | BinderException: Binder Error: Table "t1" does not have a column named "week_sta |
| h04 | hard | no | no | 1 |  |
| h05 | hard | no | no | 2 | BinderException: Binder Error: Table "t" does not have a column named "fitted" / |
| h06 | hard | no | no | 2 | BinderException: Binder Error: Table "fh" does not have a column named "day_type |
| h07 | hard | no | no | 2 | BinderException: Binder Error: Referenced table "s" not found! / Candidate table |
| h08 | hard | no | no | 2 | BinderException: Binder Error: Table "f" does not have a column named "start_sta |
| h09 | hard | no | no | 1 |  |
