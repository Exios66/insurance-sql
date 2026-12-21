"""Chapter 13: why is this query slow, and what fixed it? (M6c, `make performance`)

Each case times a query, or a dbt model, before and after one fix, checks that both
give the same answer, and records what the plan showed. It writes
results/performance.json, which the report reads (docs/performance.html).

  parquet_layout      DuckDB: one book's bootstrap draws from a 14-million-row Parquet
                      file written in draw order, then in book order
  pre_aggregation     DuckDB and Postgres: the mean bootstrap factor by line and lag,
                      joining every draw to its book, then aggregating by book first
  planner_statistics  Postgres: the a-priori model on a staging view over raw text
                      without statistics, then on analysed staging tables
  repeated_hash       Postgres and DuckDB: the bootstrap's reserve draws with the gamma
                      sampler's hash CTE inlined, then materialized

Timings depend on the machine, so they live here rather than in results.json and are
not checked by `make all`; the file says which machine and versions made them. The
Postgres cases need the server `make postgres` uses, with its build in place, and
build into a schema of their own (loss_ledger_perf). Without one, `--duckdb-only`
reruns the DuckDB cases and keeps the Postgres ones already in the file.
"""
import argparse
import datetime
import json
import os
import pathlib
import platform
import statistics
import subprocess
import sys
import time

import duckdb
import psycopg2

from paths import ROOT, warehouse_path

OUT = ROOT / "results" / "performance.json"
WORK = ROOT / "build" / "perf"
PERF_SCHEMA = "loss_ledger_perf"
PERF_MARK = "made by loss-ledger scripts/performance_study.py; dropped and rebuilt by make performance"
REPEATS = 7          # quick queries: the median of this many runs, after one warm-up
REL_TOL = 1e-9       # two answers agree when every double does, relatively
BOOK = "wkcomp:1066"           # the book the Parquet case reads
HASH_DRAWS = 100               # the repeated-hash case runs the bootstrap at this many draws
DUCK_BUILDS = 5                # DuckDB builds that model in about a second: the median of this many
STATS_TIMEOUT_S = 1200         # the planner-statistics case stops the unanalysed query here


# ---------- helpers ----------

def timed(run, repeats=None):
    """Median wall time of run() over `repeats` runs after one warm-up, and its last result."""
    repeats = repeats or REPEATS
    result = run()
    times = []
    for _ in range(repeats):
        start = time.perf_counter()
        result = run()
        times.append(time.perf_counter() - start)
    return statistics.median(times), times, result


def same_rows(a, b) -> bool:
    if len(a) != len(b):
        return False
    for ra, rb in zip(a, b):
        for x, y in zip(ra, rb):
            if isinstance(x, float) or isinstance(y, float):
                if not (x == y or abs(x - y) <= REL_TOL * max(abs(x), abs(y))):
                    return False
            elif x != y:
                return False
    return True


def walk(node):
    yield node
    for child in node.get("children", []):
        yield from walk(child)


def duck_plan(con, sql):
    """The operators of DuckDB's EXPLAIN ANALYZE, as dicts."""
    plan = json.loads(con.execute(f"explain (analyze, format json) {sql}").fetchall()[0][1])
    return [n for top in plan["operator"] for n in walk(top)]


def duck_connect():
    con = duckdb.connect()
    con.execute("set enable_progress_bar = false")
    con.execute(f"attach '{warehouse_path()}' as w (read_only)")
    con.execute("use w")
    return con


def case(case_id, engine, before, after, same, plan, **extra):
    return {"id": case_id, "engine": engine, "before": before, "after": after,
            "same_answer": same, "plan": plan, **extra}


def side(label, seconds, runs, **extra):
    return {"label": label, "seconds": seconds, "runs": runs, **extra}


# ---------- DuckDB cases ----------

def parquet_layout():
    WORK.mkdir(parents=True, exist_ok=True)
    con = duck_connect()
    files = {
        "by_draw": ("replicate, draw, triangle_id, dev_lag", WORK / "draws_by_draw.parquet"),
        "by_book": ("triangle_id, replicate, draw, dev_lag", WORK / "draws_by_book.parquet"),
    }
    for order, path in files.values():
        con.execute(f"copy (select * from int_bootstrap__draw_factors order by {order}) "
                    f"to '{path}' (format parquet)")
    query = ("select replicate, dev_lag, avg(dev_factor) as mean_factor, count(*) as draws "
             "from read_parquet('{path}') where triangle_id = '" + BOOK + "' "
             "group by replicate, dev_lag order by replicate, dev_lag")
    sides, answers = {}, {}
    for name, (_, path) in files.items():
        sql = query.format(path=path)
        seconds, runs, answers[name] = timed(lambda sql=sql: con.execute(sql).fetchall())
        scan = next(n for n in duck_plan(con, sql) if n.get("type") == "TABLE_SCAN")
        groups = con.execute(f"select count(distinct row_group_id) from parquet_metadata('{path}')").fetchone()[0]
        sides[name] = side(
            "written in draw order" if name == "by_draw" else "written in book order",
            seconds, runs, row_groups=groups,
            row_groups_scanned=scan["row_groups_scanned"], megabytes=round(path.stat().st_size / 1e6))
    rows = con.execute("select count(*) from int_bootstrap__draw_factors").fetchone()[0]
    return case("parquet_layout", "DuckDB", sides["by_draw"], sides["by_book"],
                same_rows(answers["by_draw"], answers["by_book"]),
                {"table_rows": rows, "book": BOOK,
                 "book_rows": sum(r[3] for r in answers["by_book"])},
                sql=query.format(path="draws.parquet"))


PRE_AGG_BEFORE = """select b.lob, f.dev_lag, avg(f.dev_factor) as mean_factor
from {s}int_bootstrap__draw_factors as f
inner join {s}fct_reserve_backtest as b on f.triangle_id = b.triangle_id
group by b.lob, f.dev_lag
order by b.lob, f.dev_lag"""

PRE_AGG_AFTER = """with per_book as (
    select triangle_id, dev_lag, sum(dev_factor) as total, count(dev_factor) as n
    from {s}int_bootstrap__draw_factors
    group by triangle_id, dev_lag
)

select b.lob, p.dev_lag, sum(p.total) / sum(p.n) as mean_factor
from per_book as p
inner join {s}fct_reserve_backtest as b on p.triangle_id = b.triangle_id
group by b.lob, p.dev_lag
order by b.lob, p.dev_lag"""


def join_rows_out(con, sql):
    """Rows DuckDB's hash join produces, which the final aggregate then reads."""
    return next(n for n in duck_plan(con, sql) if n.get("type") == "HASH_JOIN")["intermediate_rows"]


def pre_aggregation_duckdb():
    con = duck_connect()
    before_sql, after_sql = PRE_AGG_BEFORE.format(s=""), PRE_AGG_AFTER.format(s="")
    b_s, b_runs, b_rows = timed(lambda: con.execute(before_sql).fetchall())
    a_s, a_runs, a_rows = timed(lambda: con.execute(after_sql).fetchall())
    return case("pre_aggregation", "DuckDB",
                side("join every draw, then aggregate", b_s, b_runs,
                     join_rows=join_rows_out(con, before_sql)),
                side("aggregate by book, then join", a_s, a_runs,
                     join_rows=join_rows_out(con, after_sql)),
                same_rows(b_rows, a_rows), {"result_rows": len(a_rows)},
                before_sql=before_sql, after_sql=after_sql)


# ---------- Postgres ----------

def pg_connect(schema):
    """A connection that finds the helper functions (macros/udfs.sql) in `schema`."""
    from postgres_build import connect
    conn = connect()
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute(f"set search_path = {schema}")
    return conn


def pg_rows(conn, sql):
    with conn.cursor() as cur:
        cur.execute(sql)
        return cur.fetchall()


def walk_pg(node):
    yield node
    for child in node.get("Plans", []):
        yield from walk_pg(child)


def pg_plan(conn, sql, analyze=True, verbose=False):
    """The nodes of Postgres's EXPLAIN, as dicts: with ANALYZE, they hold actual rows too."""
    opts = ", ".join(["analyze"] * analyze + ["verbose"] * verbose + ["format json"])
    return list(walk_pg(pg_rows(conn, f"explain ({opts}) {sql}")[0][0][0]["Plan"]))


def pre_aggregation_postgres(conn):
    s = "loss_ledger."
    before_sql, after_sql = PRE_AGG_BEFORE.format(s=s), PRE_AGG_AFTER.format(s=s)
    b_s, b_runs, b_rows = timed(lambda: pg_rows(conn, before_sql))
    a_s, a_runs, a_rows = timed(lambda: pg_rows(conn, after_sql))

    def join_rows(sql):
        # a parallel plan reports rows per worker, rounded: count them in a serial plan
        with conn.cursor() as cur:
            cur.execute("set max_parallel_workers_per_gather = 0")
        join = next(n for n in pg_plan(conn, sql) if n["Node Type"] in ("Hash Join", "Merge Join", "Nested Loop"))
        with conn.cursor() as cur:
            cur.execute("reset max_parallel_workers_per_gather")
        return join["Actual Rows"]
    return case("pre_aggregation", "Postgres",
                side("join every draw, then aggregate", b_s, b_runs, join_rows=join_rows(before_sql)),
                side("aggregate by book, then join", a_s, a_runs, join_rows=join_rows(after_sql)),
                same_rows(b_rows, a_rows), {"result_rows": len(a_rows)})


def dbt_compile(model, dbt_vars, env_extra, target="postgres"):
    """The SQL dbt runs for `model` with these vars, before it is wrapped in a create table."""
    subprocess.run([str(pathlib.Path(sys.executable).parent / "dbt"), "compile", "--project-dir", "dbt",
                    "--profiles-dir", "dbt", "--target", target, "--target-path", f"target/perf_{target}",
                    "--select", model, "--vars", json.dumps(dbt_vars)],
                   cwd=ROOT, env={**os.environ, **env_extra}, capture_output=True, text=True, check=True)
    return compiled(model, target)


def dbt(args, env_extra, target="postgres"):
    """Run dbt; return {node name: (status, seconds, message)} from its run results, and its exit code."""
    target_path = f"target/perf_{target}"
    # build seeds and models, not tests: the timings are the models'
    cmd = [str(pathlib.Path(sys.executable).parent / "dbt"), "build", "--resource-type", "seed", "--resource-type", "model", "--project-dir", "dbt",
           "--profiles-dir", "dbt", "--target", target, "--target-path", target_path, *args]
    results_file = ROOT / "dbt" / target_path / "run_results.json"
    results_file.unlink(missing_ok=True)  # never read an earlier run's
    proc = subprocess.run(cmd, cwd=ROOT, env={**os.environ, **env_extra},
                          capture_output=True, text=True)
    if not results_file.exists():
        sys.exit(f"dbt did not run:\n{proc.stdout[-2000:]}{proc.stderr[-2000:]}")
    results = json.loads(results_file.read_text())
    return {r["unique_id"].split(".")[-1]: (r["status"], r["execution_time"], r.get("message"))
            for r in results["results"]}, proc.returncode


def reset_perf_schema(conn):
    rows = pg_rows(conn, f"select obj_description(oid, 'pg_namespace') from pg_namespace "
                         f"where nspname = '{PERF_SCHEMA}'")
    if rows and rows[0][0] != PERF_MARK:
        sys.exit(f"schema {PERF_SCHEMA} exists and was not made by this script; drop it yourself")
    with conn.cursor() as cur:
        cur.execute(f"drop schema if exists {PERF_SCHEMA} cascade")
        cur.execute(f"create schema {PERF_SCHEMA}")
        cur.execute(f"comment on schema {PERF_SCHEMA} is %s", (PERF_MARK,))


def compiled(model, target):
    path = next((ROOT / "dbt" / f"target/perf_{target}" / "compiled").rglob(f"{model}.sql"))
    return path.read_text()


def costliest_repeat(root):
    """The node a nested loop re-ran most expensively: how often, how long each time, and
    how many outer rows the planner expected against how many came."""
    best = None

    def walk(node, parent):
        nonlocal best
        loops = node.get("Actual Loops", 1)
        if parent is not None and parent["Node Type"] == "Nested Loop" and loops > 1:
            total = loops * node["Actual Total Time"]
            if best is None or total > best["seconds"] * 1000:
                outer = parent["Plans"][0]
                best = {"node": node["Node Type"], "loops": loops, "ms_per_loop": node["Actual Total Time"],
                        "seconds": total / 1000, "outer_estimated": outer["Plan Rows"],
                        "outer_actual": outer["Actual Rows"]}
        for child in node.get("Plans", []):
            walk(child, node)
    walk(root, None)
    return best


def timed_create(conn, table, sql, timeout_s=None):
    """Build `table` from `sql` under EXPLAIN ANALYZE: its plan root and execution seconds,
    or None if the statement timeout stopped it."""
    with conn.cursor() as cur:
        cur.execute(f"drop table if exists {table}")
        if timeout_s:
            cur.execute(f"set statement_timeout = {timeout_s * 1000}")
        try:
            cur.execute(f"explain (analyze, format json) create table {table} as {sql}")
            out = cur.fetchall()[0][0][0]
        except psycopg2.errors.QueryCanceled:
            return None, None
        finally:
            cur.execute("set statement_timeout = 0")
    return out["Plan"], out["Execution Time"] / 1000


def planner_statistics(conn):
    """The a-priori model on staging views with no statistics, then on analysed tables.
    Both sides are timed the same way: the model's SQL as a create table, under EXPLAIN ANALYZE."""
    env = {"LOSS_LEDGER_PG_SCHEMA": PERF_SCHEMA}
    reset_perf_schema(conn)
    untuned = {"postgres_tuning": False}
    upstream, _ = dbt(["--select", "+fct_reserve_apriori", "--exclude", "fct_reserve_apriori",
                       "--vars", json.dumps(untuned)], env)
    assert all(s == "success" for s, _, _ in upstream.values()), upstream
    before_sql = dbt_compile("fct_reserve_apriori", untuned, env)
    estimate = pg_plan(conn, before_sql, analyze=False)
    b_root, b_seconds = timed_create(conn, f"{PERF_SCHEMA}.apriori_untuned", before_sql, STATS_TIMEOUT_S)
    b_finished = b_root is not None
    b_answer = pg_rows(conn, f"select * from {PERF_SCHEMA}.apriori_untuned order by 1, 2") if b_finished else None

    tuned, _ = dbt(["--select", "+fct_reserve_apriori"], env)
    assert all(s == "success" for s, _, _ in tuned.values()), tuned
    after_sql = compiled("fct_reserve_apriori", "postgres")
    a_root, a_seconds = timed_create(conn, f"{PERF_SCHEMA}.apriori_tuned", after_sql)
    a_answer = pg_rows(conn, f"select * from {PERF_SCHEMA}.apriori_tuned order by 1, 2")
    main = pg_rows(conn, "select * from loss_ledger.fct_reserve_apriori order by 1, 2")
    after_plan = list(walk_pg(a_root))
    main_ok = same_rows(a_answer, main)

    def years(nodes, key):
        """The `years` CTE (every accident year of every quality book): rows estimated or actual."""
        return next(n[key] for n in nodes if n.get("Subplan Name") == "CTE years")

    def joins(nodes):
        kinds = [n["Node Type"] for n in nodes if n["Node Type"] in ("Nested Loop", "Hash Join", "Merge Join")]
        return {k: kinds.count(k) for k in sorted(set(kinds))}
    return case(
        "planner_statistics", "Postgres",
        side("staging views over raw text, no statistics", b_seconds, [b_seconds] if b_finished else [],
             finished=b_finished, stopped_after=None if b_finished else STATS_TIMEOUT_S,
             joins=joins(estimate), years_estimated=years(estimate, "Plan Rows"),
             repeated=costliest_repeat(b_root) if b_finished else None),
        side("staging tables, analysed as built", a_seconds, [a_seconds], finished=True,
             joins=joins(after_plan), years_estimated=years(after_plan, "Plan Rows"),
             repeated=costliest_repeat(a_root)),
        # None only where the untuned query was stopped and has no answer to compare; the
        # tuned answer is still held to the main build's either way
        (same_rows(b_answer, a_answer) and main_ok) if b_finished else (None if main_ok else False),
        {"same_as_main_build": main_ok, "years_actual": years(after_plan, "Actual Rows"),
         "model_seconds_in_dbt": round(tuned["fct_reserve_apriori"][1], 3)})


def hash_calls(nodes):
    """Calls of the bootstrap's hash in a verbose plan: rng_hash, or md5 where Postgres inlined it."""
    text = json.dumps(nodes)
    return max(text.count("rng_hash("), text.count("md5("))


def repeated_hash_postgres(conn):
    env = {"LOSS_LEDGER_PG_SCHEMA": PERF_SCHEMA}
    draws = {"bootstrap_draws": HASH_DRAWS}
    built, _ = dbt(["--select", "+int_bootstrap__reserve_draws", "--vars", json.dumps(draws)], env)
    assert all(s == "success" for s, _, _ in built.values()), built
    after_seconds = built["int_bootstrap__reserve_draws"][1]
    after_rows = pg_rows(conn, f"select * from {PERF_SCHEMA}.int_bootstrap__reserve_draws order by 1, 2, 3")
    sql_after = compiled("int_bootstrap__reserve_draws", "postgres")
    hashes_after = hash_calls(pg_plan(conn, sql_after, analyze=False, verbose=True))
    inlined = {**draws, "materialize_hashes": False}
    before, _ = dbt(["--select", "int_bootstrap__reserve_draws", "--vars", json.dumps(inlined)], env)
    b_status, before_seconds, _ = before["int_bootstrap__reserve_draws"]
    assert b_status == "success", before
    before_rows = pg_rows(conn, f"select * from {PERF_SCHEMA}.int_bootstrap__reserve_draws order by 1, 2, 3")
    sql_before = compiled("int_bootstrap__reserve_draws", "postgres")
    hashes_before = hash_calls(pg_plan(conn, sql_before, analyze=False, verbose=True))
    return case("repeated_hash", "Postgres",
                side("hash CTE inlined", before_seconds, [before_seconds], hash_calls_in_plan=hashes_before),
                side("hash CTE materialized", after_seconds, [after_seconds], hash_calls_in_plan=hashes_after),
                same_rows(before_rows, after_rows), {"draws": HASH_DRAWS, "rows": len(after_rows)})


def repeated_hash_duckdb():
    """The same two builds on DuckDB, which take about a second: the median of DUCK_BUILDS each."""
    db = WORK / "repeated_hash.duckdb"
    WORK.mkdir(parents=True, exist_ok=True)
    db.unlink(missing_ok=True)
    env = {"LOSS_LEDGER_DB": str(db)}
    draws = {"bootstrap_draws": HASH_DRAWS}
    built, _ = dbt(["--select", "+int_bootstrap__reserve_draws", "--vars", json.dumps(draws)], env, target="duckdb")
    assert all(s == "success" for s, _, _ in built.values()), built

    def snapshot():
        with duckdb.connect(str(db), read_only=True) as con:
            return con.execute("select * from int_bootstrap__reserve_draws order by 1, 2, 3").fetchall()

    def builds(dbt_vars):
        times = []
        for _ in range(DUCK_BUILDS):
            run, _ = dbt(["--select", "int_bootstrap__reserve_draws", "--vars", json.dumps(dbt_vars)], env, target="duckdb")
            status, secs, _ = run["int_bootstrap__reserve_draws"]
            assert status == "success", run
            times.append(secs)
        return statistics.median(times), times, snapshot()
    a_s, a_runs, after_rows = builds(draws)
    b_s, b_runs, before_rows = builds({**draws, "materialize_hashes": False})
    return case("repeated_hash", "DuckDB",
                side("hash CTE inlined", b_s, b_runs),
                side("hash CTE materialized", a_s, a_runs),
                same_rows(before_rows, after_rows), {"draws": HASH_DRAWS, "rows": len(after_rows)})


# ---------- main ----------

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--duckdb-only", action="store_true",
                        help="rerun the DuckDB cases and keep the Postgres ones already in the file")
    args = parser.parse_args()
    cases = [parquet_layout(), pre_aggregation_duckdb(), repeated_hash_duckdb()]
    postgres_version = None
    if args.duckdb_only:
        old = json.loads(OUT.read_text()) if OUT.exists() else {"cases": [], "machine": {}}
        cases += [c for c in old["cases"] if c["engine"] == "Postgres"]
        postgres_version = old["machine"].get("postgres")
    else:
        main_conn, perf_conn = pg_connect("loss_ledger"), pg_connect(PERF_SCHEMA)
        postgres_version = pg_rows(main_conn, "show server_version")[0][0]
        cases += [pre_aggregation_postgres(main_conn), planner_statistics(perf_conn),
                  repeated_hash_postgres(perf_conn)]
    out = {
        "made": datetime.date.today().isoformat(),
        "machine": {"cpus": os.cpu_count(), "system": platform.system(), "machine": platform.machine(),
                    "duckdb": duckdb.__version__, "postgres": postgres_version},
        "repeats": REPEATS,
        "cases": cases,
    }
    OUT.write_text(json.dumps(out, indent=2) + "\n")
    for c in cases:
        b, a = c["before"]["seconds"], c["after"]["seconds"]
        print(f"{c['engine']:9s} {c['id']:19s} before {b if b is None else round(b, 3)} s, "
              f"after {round(a, 3)} s, same answer: {c['same_answer']}")
    return 0 if all(c["same_answer"] is not False for c in cases) else 1


if __name__ == "__main__":
    sys.exit(main())
