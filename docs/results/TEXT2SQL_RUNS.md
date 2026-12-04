# Text-to-SQL runs

full = schema docs + worked examples; no_docs = column types only; no_fewshot = no worked examples.

| model | config | strict | lenient | easy | medium | hard | executed | latency |
|---|---|---|---|---|---|---|---|---|
| ollama/qwen2.5-coder:3b | full | 40.0% | 42.5% | 53.3% | 43.8% | 11.1% | 70.0% | 2.67 s |
| ollama/qwen2.5-coder:3b | no_docs | 40.0% | 42.5% | 60.0% | 37.5% | 11.1% | 70.0% | 2.34 s |
| ollama/qwen2.5-coder:3b | no_fewshot | 32.5% | 37.5% | 40.0% | 31.2% | 22.2% | 70.0% | 3.22 s |
| ollama/qwen2.5-coder:7b | full | 57.5% | 65.0% | 60.0% | 68.8% | 33.3% | 92.5% | 4.65 s |
