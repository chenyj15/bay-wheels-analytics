# Text-to-SQL runs

full = schema docs + worked examples; no_docs = column types only; no_fewshot = no worked examples. 95% CI is the Wilson interval on strict accuracy.

| model | config | strict | 95% CI | lenient | easy | medium | hard | executed | latency |
|---|---|---|---|---|---|---|---|---|---|
| ollama/qwen2.5-coder:3b | full | 40.0% | 26%–55% | 42.5% | 53.3% | 43.8% | 11.1% | 70.0% | 2.67 s |
| ollama/qwen2.5-coder:3b | no_docs | 40.0% | 26%–55% | 42.5% | 60.0% | 37.5% | 11.1% | 70.0% | 2.34 s |
| ollama/qwen2.5-coder:3b | no_fewshot | 32.5% | 20%–48% | 37.5% | 40.0% | 31.2% | 22.2% | 70.0% | 3.22 s |
| ollama/qwen2.5-coder:7b | full | 57.5% | 42%–71% | 65.0% | 60.0% | 68.8% | 33.3% | 92.5% | 4.65 s |

## Paired comparisons (strict)

Questions only A got right, only B got right, and the exact McNemar p-value. With 40
questions, differences of a few questions are not evidence of a real difference.

| A | B | only A | only B | p |
|---|---|---|---|---|
| qwen2.5-coder:3b full | qwen2.5-coder:3b no_docs | 3 | 3 | 1.000 |
| qwen2.5-coder:3b full | qwen2.5-coder:3b no_fewshot | 5 | 2 | 0.453 |
| qwen2.5-coder:3b full | qwen2.5-coder:7b full | 2 | 9 | 0.065 |
| qwen2.5-coder:3b no_docs | qwen2.5-coder:3b no_fewshot | 6 | 3 | 0.508 |
| qwen2.5-coder:3b no_docs | qwen2.5-coder:7b full | 2 | 9 | 0.065 |
| qwen2.5-coder:3b no_fewshot | qwen2.5-coder:7b full | 1 | 11 | 0.006 |
