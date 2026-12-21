# Loss Ledger: run everything from the repository root.
#   make all      fetch + verify data, build and test the warehouse, run the golden tests
#   make results  re-export results/ after a change to the models (then commit the diff)
#   make report   rebuild the published pages in docs/ from results/
#   make console-check  run every casebook query in Chromium on DuckDB-WASM (needs Node and Playwright)

DBT      := uv run dbt
DBT_ARGS := --project-dir dbt --profiles-dir dbt

.PHONY: all setup data build test results report console-check dbt-docs clean

# Targets share one DuckDB file, and tests read what build writes: never run them in
# parallel, even under make -j.
.NOTPARALLEL:

all: build test

setup:
	uv sync

data:
	uv run python scripts/fetch_data.py

build: data
	mkdir -p build
	$(DBT) build $(DBT_ARGS)

test:
	uv run pytest

results:
	uv run python scripts/export_results.py
	uv run python scripts/export_console_data.py

report:
	uv run python scripts/build_report.py

console-check:
	uv run python scripts/casebook_results.py build/casebook_expected.json
	NODE_PATH="$$(npm root -g)$${NODE_PATH:+:$$NODE_PATH}" node scripts/check_console.cjs build/casebook_expected.json

dbt-docs:
	$(DBT) docs generate $(DBT_ARGS)

clean:
	rm -rf build dbt/target dbt/logs logs
