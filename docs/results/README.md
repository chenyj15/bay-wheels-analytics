# Generated results

Everything in this folder is written by the pipeline, not by hand:

- `make results` writes `RESULTS.md`, `summary.json` and one CSV per table (see
  `src/bwa/results.py` for the queries).
- `make eval` and `make eval-ablations` write `text2sql_*.md` and `text2sql_*.json`.

The first full run on the real Bay Wheels data is pending.
