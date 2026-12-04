# Text-to-SQL assistant

## Run it locally (free, no API key)

1. Install [Ollama](https://ollama.com/) and start it (`ollama serve`, or open the desktop app).
2. Pull a model. Pick one that fits your machine's memory:

   | RAM | Model | Pull |
   |---|---|---|
   | 8 GB | Qwen2.5-Coder 3B | `ollama pull qwen2.5-coder:3b` |
   | 16 GB | Qwen2.5-Coder 7B (default) | `ollama pull qwen2.5-coder:7b` |
   | 32 GB+ | Qwen2.5-Coder 14B | `ollama pull qwen2.5-coder:14b` |

3. Build a warehouse (`make run-sample` or `make real`), then:

   ```bash
   export BWA_LLM_MODEL=qwen2.5-coder:7b      # only if you pulled a different one
   make ask Q="Which 5 stations have the most trip starts on weekday mornings?"
   make dashboard                             # "Ask the data" page
   ```

The client calls Ollama's native `/api/chat` with `num_ctx=16384`. Ollama's default context
window is smaller than the schema prompt and it truncates silently, which looks like the model
"ignoring" tables. Override with `BWA_LLM_NUM_CTX`.

## Other providers

Any OpenAI-compatible endpoint works:

```bash
export BWA_LLM_PROVIDER=openai
export BWA_LLM_BASE_URL=https://<provider>/v1
export BWA_LLM_API_KEY=...
export BWA_LLM_MODEL=<model name>
```

## Evaluate

```bash
make eval              # docs/results/text2sql_full.{md,json}
make eval-ablations    # text2sql_no_docs.*, text2sql_no_fewshot.*
bwa eval --limit 5     # quick smoke run
```

Each report lists execution accuracy overall and by difficulty, how often the SQL ran at all,
how many answers the repair round fixed, the median latency, and the outcome per question.

Run the evaluation on the real-data warehouse for the numbers you quote. On the synthetic sample,
some answers are easier (fewer stations, no ties), so its accuracy is not representative.

## Safety model

The model's output is untrusted input. Five independent layers stand between it and the data:

1. sqlglot parse: exactly one statement, and it must be a query;
2. no DDL, DML or session statements anywhere in the syntax tree;
3. tables must be schema-qualified into `core`, `ops`, `analytics` or `quality` (or be a CTE);
   table functions, file paths and file-reading functions are rejected;
4. a row limit is added when the query has none;
5. execution on a DuckDB connection opened read-only with external access disabled, under a
   timeout.

`tests/test_guard.py` lists the cases that must be rejected.
