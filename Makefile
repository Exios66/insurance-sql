# Loss Ledger: run everything from the repository root.
#   make all      lint the SQL, fetch + verify data, build and test the warehouse, run the golden tests
#   make lint     sqlfluff over the dbt models, their tests and the casebook (.sqlfluff)
#   make results  re-export results/ after a change to the models (then commit the diff)
#   make report   rebuild the published pages in docs/ from results/
#   make console-check  run every casebook query in Chromium on DuckDB-WASM (needs Node and Playwright)
#   make interface-check  use the search, menus, enlarged charts and theme in three browser engines
#                  (needs Node and Playwright)
#   make postgres  run the staging, quality and reserving models on Postgres 16 and compare
#                  every table with DuckDB's (needs a server: see README, "Postgres")
#   make performance  chapter 13: time four fixes before and after on DuckDB and Postgres,
#                  into results/performance.json (needs make postgres's server and build first)

DBT      := uv run dbt
DBT_ARGS := --project-dir dbt --profiles-dir dbt

.PHONY: all setup lint data build test results report console-check interface-check postgres performance dbt-docs clean

# Targets share one DuckDB file, and tests read what build writes: never run them in
# parallel, even under make -j.
.NOTPARALLEL:

all: lint build test

setup:
	uv sync

lint:
	uv run sqlfluff lint dbt/models dbt/tests casebook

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

interface-check:
	NODE_PATH="$$(npm root -g)$${NODE_PATH:+:$$NODE_PATH}" node scripts/check_interface.cjs

postgres:
	uv run python scripts/postgres_build.py
	LOSS_LEDGER_POSTGRES=1 uv run pytest tests/test_postgres.py

performance:
	uv run python scripts/performance_study.py

dbt-docs:
	$(DBT) docs generate $(DBT_ARGS)

clean:
	rm -rf build dbt/target dbt/logs logs
