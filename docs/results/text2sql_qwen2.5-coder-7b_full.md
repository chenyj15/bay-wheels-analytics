# Text-to-SQL evaluation: ollama/qwen2.5-coder:7b, full

40 questions. Scoring rules: src/bwa/assistant/evaluate.py.

| metric | value |
|---|---|
| execution accuracy (strict) | 57.5% |
| execution accuracy (lenient) | 65.0% |
| strict, easy | 60.0% |
| strict, medium | 68.8% |
| strict, hard | 33.3% |
| query executed | 92.5% |
| fixed by the repair round | 1 |
| median latency | 4.65 s |

| id | difficulty | strict | lenient | attempts | error |
|---|---|---|---|---|---|
| e01 | easy | yes | yes | 1 |  |
| e02 | easy | yes | yes | 1 |  |
| e03 | easy | yes | yes | 1 |  |
| e04 | easy | yes | yes | 1 |  |
| e05 | easy | yes | yes | 1 |  |
| e06 | easy | yes | yes | 1 |  |
| e07 | easy | yes | yes | 1 |  |
| e08 | easy | no | no | 1 |  |
| e09 | easy | no | no | 1 |  |
| e10 | easy | yes | yes | 1 |  |
| e11 | easy | yes | yes | 1 |  |
| e12 | easy | no | yes | 1 |  |
| e13 | easy | no | no | 1 |  |
| e14 | easy | no | no | 1 |  |
| e15 | easy | no | no | 1 |  |
| m01 | medium | no | no | 2 | ConversionException: Conversion Error: Unimplemented type for cast (INTEGER -> D |
| m02 | medium | no | no | 1 |  |
| m03 | medium | no | no | 1 |  |
| m04 | medium | yes | yes | 1 |  |
| m05 | medium | yes | yes | 1 |  |
| m06 | medium | yes | yes | 1 |  |
| m07 | medium | yes | yes | 1 |  |
| m08 | medium | yes | yes | 1 |  |
| m09 | medium | yes | yes | 1 |  |
| m10 | medium | yes | yes | 2 |  |
| m11 | medium | yes | yes | 1 |  |
| m12 | medium | yes | yes | 1 |  |
| m13 | medium | yes | yes | 1 |  |
| m14 | medium | no | yes | 1 |  |
| m15 | medium | yes | yes | 1 |  |
| m16 | medium | no | yes | 1 |  |
| h01 | hard | yes | yes | 1 |  |
| h02 | hard | yes | yes | 1 |  |
| h03 | hard | no | no | 2 | BinderException: Binder Error: Cannot compare values of type INTEGER and type TI |
| h04 | hard | no | no | 1 |  |
| h05 | hard | no | no | 1 |  |
| h06 | hard | no | no | 1 |  |
| h07 | hard | no | no | 1 |  |
| h08 | hard | yes | yes | 1 |  |
| h09 | hard | no | no | 2 | BinderException: Binder Error: Referenced table "core.dim_station" not found! /  |
