SHELL := /bin/bash
PY ?= python
START ?= 2025-11
END ?= 2026-10
export BWA_DB ?= $(CURDIR)/warehouse/bay_wheels.duckdb
DBT_FLAGS := --project-dir dbt --profiles-dir dbt

.PHONY: help install lint test sample run-sample rerun-sample broken-demo download real build \
        build-full results results-sample status dashboard docs ask eval eval-ablations clean

help: ## list targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  %-15s %s\n", $$1, $$2}'

install: ## install the package with dev tools
	$(PY) -m pip install -e ".[dev]"

lint: ## ruff lint + format check
	ruff check . && ruff format --check .

test: ## pytest (builds its own sample warehouse in a temp dir)
	$(PY) -m pytest

sample: ## write the deterministic synthetic sample to data/sample
	bwa sample --out data/sample

run-sample: sample ## sample -> load -> dbt build
	bwa load --data-dir data/sample
	dbt build $(DBT_FLAGS)

rerun-sample: ## load the same files again: every file is skipped, rebuild is identical
	bwa load --data-dir data/sample
	dbt build $(DBT_FLAGS)

broken-demo: ## a file in the old Ford GoBike layout is rejected with exit code 3
	bwa sample --broken --out data/broken
	@set +e; bwa load --data-dir data/broken; code=$$?; set -e; \
	  echo "bwa load exit code: $$code"; test $$code -eq 3

download: ## real data: make download START=2025-11 END=2026-10
	bwa download --start $(START) --end $(END) --out data/raw

real: download ## download, load and build the real data
	bwa load --data-dir data/raw
	dbt build $(DBT_FLAGS)

build: ## dbt build (seed, run, test) on whatever is loaded
	dbt build $(DBT_FLAGS)

build-full: ## rebuild after Lyft re-publishes a month
	dbt build $(DBT_FLAGS) --full-refresh

results: ## regenerate docs/results from the warehouse
	bwa results --out docs/results

results-sample: ## sample results to out/ (not committed)
	bwa results --out out/sample-results

status: ## load manifest
	bwa status

dashboard: ## Streamlit dashboard on http://localhost:8501
	streamlit run dashboard/app.py

docs: ## dbt docs and lineage graph on http://localhost:8081
	dbt docs generate $(DBT_FLAGS) && dbt docs serve $(DBT_FLAGS) --port 8081

ask: ## make ask Q="Which station has the most weekday morning departures?"
	bwa ask "$(Q)"

eval: ## Text-to-SQL evaluation (needs a model; see docs/TEXT2SQL.md)
	bwa eval --out docs/results

eval-ablations: ## same, without column docs and without worked examples
	bwa eval --out docs/results --no-docs
	bwa eval --out docs/results --no-fewshot

clean: ## remove generated data, warehouse and dbt artifacts
	rm -rf warehouse data/sample data/broken dbt/target dbt/logs out
