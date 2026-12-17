# Loss Ledger: run everything from the repository root.
#   make all      fetch + verify data, build and test the warehouse, run the golden tests
#   make results  re-export results/ after a change to the models (then commit the diff)
#   make report   rebuild the published page, docs/index.html, from results/

DBT      := uv run dbt
DBT_ARGS := --project-dir dbt --profiles-dir dbt

.PHONY: all setup data build test results report dbt-docs clean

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

report:
	uv run python scripts/build_report.py

dbt-docs:
	$(DBT) docs generate $(DBT_ARGS)

clean:
	rm -rf build dbt/target dbt/logs logs
