# Loss Ledger: run everything from the repository root.
#   make all      fetch + verify data, build and test the warehouse, run the golden tests
#   make results  re-export results/ after a change to the models (then commit the diff)

DBT      := uv run dbt
DBT_ARGS := --project-dir dbt --profiles-dir dbt

.PHONY: all setup data build test results docs clean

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

docs:
	$(DBT) docs generate $(DBT_ARGS)

clean:
	rm -rf build dbt/target dbt/logs logs
