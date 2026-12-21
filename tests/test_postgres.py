"""M6b: the staging, quality and reserving models give the same numbers on Postgres 16.

`make postgres` builds them there (scripts/postgres_build.py), then runs this file. For
every table and view it built, Postgres copies the rows out as CSV (it prints each
double with the shortest digits that read back to the same double) and DuckDB compares
them with the warehouse relation of the same name: the same columns, the same number of
rows and, with both sides sorted the same way, the same values. Text, integers, dates
and booleans must be equal; doubles must agree to a relative 1e-9, as the casebook's
do, because the two engines add a sum's terms in different orders. The bootstrap's net
reserve columns may instead agree to 1e-10 of the gross sums they net (GROSS_TOL).

The tests that read Postgres are skipped unless LOSS_LEDGER_POSTGRES=1, so `make all`
needs no Postgres server; the check of the tolerance itself runs everywhere.
"""
import os
import pathlib
import sys

import duckdb
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
DBT = ROOT / "dbt"
sys.path.insert(0, str(ROOT / "scripts"))
from paths import warehouse_path  # noqa: E402

needs_postgres = pytest.mark.skipif(
    os.environ.get("LOSS_LEDGER_POSTGRES") != "1",
    reason="needs a Postgres build: run `make postgres`")

REL_TOL = 1e-9
# The bootstrap's reserve draws net two gross sums of increments, which both engines
# add in their own order. A net amount, or a gross side far smaller than the other,
# can then differ by more than REL_TOL of itself while matching to about 1e-15 of the
# gross amounts it came from: on 2.7 million draws the largest difference was 4.1e-12
# of positive_increments + negative_increments. In a table with both gross columns,
# these columns also pass within GROSS_TOL of that gross sum; every other double is
# held to REL_TOL alone.
GROSS_TOL = 1e-10
GROSS = ("positive_increments", "negative_increments")
NETTED = GROSS + ("mean_reserve", "reserve")
SCHEMA = "loss_ledger"

# What dbt/selectors.yml's postgres_portable builds: the core, quality and reserving
# marts and every model upstream of them (all of staging and intermediate outside the
# pricing and ledger folders).
MODELS = sorted(
    p.stem for pattern in ("models/staging/*.sql", "models/intermediate/*.sql",
                           "models/marts/core/*.sql", "models/marts/quality/*.sql",
                           "models/marts/reserving/*.sql")
    for p in DBT.glob(pattern))
SEEDS = sorted(p.stem for p in (DBT / "seeds").glob("*.csv"))

FLOAT_TYPES = ("DOUBLE", "FLOAT", "REAL", "DECIMAL")
INT_TYPES = ("TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT",
             "UTINYINT", "USMALLINT", "UINTEGER", "UBIGINT", "UHUGEINT")


@pytest.fixture(scope="module")
def pg():
    from postgres_build import connect
    conn = connect()
    conn.autocommit = True   # a failed query must not abort the next test's
    yield conn
    conn.close()


@pytest.fixture(scope="module")
def duck():
    con = duckdb.connect()
    con.execute(f"attach '{warehouse_path()}' as w (read_only)")
    yield con
    con.close()


def pg_relations(pg) -> list[str]:
    with pg.cursor() as cur:
        cur.execute("select table_name from information_schema.tables where table_schema = %s",
                    (SCHEMA,))
        return sorted(r[0] for r in cur.fetchall())


@needs_postgres
def test_postgres_built_every_model_in_scope(pg):
    built = set(pg_relations(pg))
    assert set(MODELS) - built == set(), "models missing on Postgres"
    assert built - set(MODELS) <= set(SEEDS), "relations on Postgres that no model in scope makes"
    assert len(MODELS) == 36


def kind(duck_type: str) -> str:
    base = duck_type.split("(")[0]
    if base in FLOAT_TYPES:
        return "float"
    if base in INT_TYPES:
        return "int"
    if base == "BOOLEAN":
        return "bool"
    return "exact"


def same_double(a: str, b: str, gross: str | None = None) -> str:
    """DuckDB SQL: doubles a and b agree. Equal (infinities and NaN included), both NULL,
    or both finite and within REL_TOL of each other, or, given the SQL of a gross amount,
    within GROSS_TOL of it: a finite value never matches an infinity or NaN."""
    bound = f"{REL_TOL} * greatest(abs({a}), abs({b}))"
    if gross is not None:
        bound = f"greatest({bound}, {GROSS_TOL} * abs({gross}))"
    return (f"coalesce({a} = {b} or (isfinite({a}) and isfinite({b}) and abs({a} - {b}) "
            f"<= {bound}), {a} is null and {b} is null)")


def test_double_comparison_rejects_what_it_should():
    """The tolerance in same_double, checked without a server: it runs in `make all`."""
    pairs = {  # (a, b): agree?
        ("1.0", "1.0"): True, ("1.0", "1.0 + 5e-10"): True, ("-3e300", "-3e300 * (1 + 5e-10)"): True,
        ("NULL", "NULL"): True, ("'inf'", "'inf'"): True, ("'-inf'", "'-inf'"): True,
        ("'nan'", "'nan'"): True,
        ("1.0", "1.0 + 2e-9"): False, ("1.0", "1.1"): False, ("0.0", "1e-300"): False,
        ("1.0", "NULL"): False, ("NULL", "1.0"): False, ("1.0", "'inf'"): False,
        ("'inf'", "1.0"): False, ("1.0", "'-inf'"): False, ("1.0", "'nan'"): False,
        ("'nan'", "1.0"): False, ("'inf'", "'-inf'"): False, ("'inf'", "'nan'"): False,
    }
    con = duckdb.connect()
    for (a, b), agree in pairs.items():
        got = con.execute(f"select {same_double('a', 'b')} "
                          f"from (select cast({a} as double) as a, cast({b} as double) as b)").fetchone()[0]
        assert got is agree, (a, b)
    # with a gross amount of 1e6: 4e-5 against 4e-5 + 5e-5 is 5e-11 of the gross, and
    # agrees; + 2e-4 is 2e-10 of it, and does not; the gross never excuses non-finite values
    gross_pairs = {("4e-5", "4e-5 + 5e-5"): True, ("4e-5", "4e-5 + 2e-4"): False,
                   ("1.0", "'inf'"): False, ("'nan'", "1.0"): False, ("1.0", "NULL"): False}
    for (a, b), agree in gross_pairs.items():
        got = con.execute(f"select {same_double('a', 'b', gross='g')} from (select cast({a} as double) "
                          f"as a, cast({b} as double) as b, 1e6::double as g)").fetchone()[0]
        assert got is agree, (a, b, "gross 1e6")


@needs_postgres
@pytest.mark.parametrize("name", MODELS + SEEDS)
def test_relation_matches_duckdb(name, pg, duck, tmp_path):
    if name in SEEDS and name not in pg_relations(pg):
        pytest.skip(f"seed {name} is not in scope")
    columns = duck.execute(f"describe w.{name}").fetchall()
    names = [c[0] for c in columns]
    kinds = {c[0]: kind(c[1]) for c in columns}
    with pg.cursor() as cur:
        cur.execute("""select column_name from information_schema.columns
                       where table_schema = %s and table_name = %s order by ordinal_position""",
                    (SCHEMA, name))
        assert [r[0] for r in cur.fetchall()] == names, "column names or order differ"
        # booleans leave Postgres as 0 and 1, so DuckDB need not parse 't' and 'f'
        select = ", ".join(f'"{n}"::int' if kinds[n] == "bool" else f'"{n}"' for n in names)
        out = tmp_path / f"{name}.csv"
        with out.open("w") as f:
            cur.copy_expert(f'copy (select {select} from {SCHEMA}."{name}") '
                            f"to stdout with (format csv, header true)", f)

    read_type = {"float": "DOUBLE", "int": "HUGEINT", "bool": "INTEGER", "exact": "VARCHAR"}
    csv_columns = "{" + ", ".join(f"'{n}': '{read_type[kinds[n]]}'" for n in names) + "}"
    duck.execute(f"""create or replace temp view p as
                     select * from read_csv('{out}', header = true, columns = {csv_columns},
                                            allow_quoted_nulls = false)""")
    as_read = {"float": "{} :: DOUBLE", "int": "{} :: HUGEINT", "bool": "{} :: INTEGER",
               "exact": "{} :: VARCHAR"}
    duck.execute("create or replace temp view q as select "
                 + ", ".join(as_read[kinds[n]].format(f'"{n}"') + f' as "{n}"' for n in names)
                 + f" from w.{name}")

    counts = duck.execute("select (select count(*) from p), (select count(*) from q)").fetchall()[0]
    assert counts[0] == counts[1], f"{counts[0]} rows on Postgres, {counts[1]} in DuckDB"

    # Sort both sides by the exact columns first, then the doubles, and pair rows by rank.
    order = ", ".join(f'"{n}"' for n in sorted(names, key=lambda n: kinds[n] == "float"))
    ranked = "select *, row_number() over (order by {o}) as rn__ from {t}"
    same = []
    for n in names:
        a, b = f'p."{n}"', f'q."{n}"'
        if kinds[n] == "float":
            netted = n in NETTED and all(g in names for g in GROSS)
            same.append(same_double(a, b, gross=" + ".join(f'abs(q."{g}")' for g in GROSS)
                                    if netted else None))
        else:
            same.append(f"{a} is not distinct from {b}")
    bad = duck.execute(f"""
        with p as ({ranked.format(o=order, t='p')}), q as ({ranked.format(o=order, t='q')})
        select p.rn__, {', '.join(f'p."{n}", q."{n}"' for n in names)}
        from p join q using (rn__)
        where not ({' and '.join(same)})
        order by p.rn__ limit 5""").fetchall()
    total = duck.execute(f"""
        with p as ({ranked.format(o=order, t='p')}), q as ({ranked.format(o=order, t='q')})
        select count(*) from p join q using (rn__) where not ({' and '.join(same)})""").fetchall()[0][0]
    assert total == 0, f"{total} of {counts[0]} rows differ; first (rank, then Postgres and DuckDB per column): {bad}"


def duckdb_with_udfs() -> duckdb.DuckDBPyConnection:
    """An in-memory DuckDB with the warehouse's own helper macros (macros/udfs.sql)."""
    text = (DBT / "macros" / "udfs.sql").read_text()
    body = text.split("{% macro duckdb__create_udfs() %}")[1].split("{% endmacro %}")[0]
    con = duckdb.connect()
    con.execute(body)
    return con


# The same SQL text runs on both engines; each row is a function at one input. The
# inputs reach the edges: |z| up to 40 (where exp(-z^2/2) underflows), NULLs inside
# groups, groups of one and of all NULLs, even and odd group sizes, text and integer
# random keys.
FUNCTION_QUERIES = {
    "norm_cdf and erf_approx": """
        select i, norm_cdf(z), erf_approx(z)
        from (select i, cast(i as double precision) / 5 - 40 as z from range(0, 401) as t(i)) as g
        order by i""",
    "lognorm_cdf and interval_score": """
        select i, lognorm_cdf(x, 100.0, 35.0), lognorm_cdf(x, 1e6, 4e5),
               interval_score(80.0, 120.0, x, 0.05)
        from (select i, cast(i as double precision) * 1.7 - 20 as x from range(0, 200) as t(i)) as g
        order by i""",
    "rng_hash and rng_uniform": """
        select i, rng_uniform(rng_hash(20071231, 'resid', 'comauto:' || i, i % 3, i, i % 7), 0),
               rng_uniform(rng_hash(20071231, 'gamma_pos', 'wkcomp:' || i, 1, i * 13, 0), 1),
               rng_uniform(rng_hash(20071231, 'resid', 'ppauto:' || i, 2, i, (1998 + i % 10) || '.' || (i % 10 + 1)), 2)
        from range(0, 500) as t(i)
        order by i""",
    "median, quantile_cont, arg_min, arg_max and product": """
        with v as (
            select i % 23 as g, i,
                   case when i % 11 = 0 then null
                        else cast((i * 37) % 101 as double precision) / 7 end as x
            from range(0, 400) as t(i)
            union all select 100, 1, null
            union all select 101, 1, 2.5
        )
        select g, median(x), quantile_cont(x, 0.025), quantile_cont(x, 0.75),
               arg_min(x, i), arg_max(x, i), arg_min(i, x), arg_max(i, x),
               product(1 + x / 1000), count(x)
        from v group by g order by g""",
    "median as a window function": """
        select i, median(x) over (partition by i % 5)
        from (select i, cast((i * 53) % 97 as double precision) as x from range(0, 60) as t(i)) as v
        order by i""",
}


@needs_postgres
@pytest.mark.parametrize("name", FUNCTION_QUERIES)
def test_helper_functions_match_duckdb(name, pg):
    query = FUNCTION_QUERIES[name]
    want = duckdb_with_udfs().execute(query).fetchall()
    with pg.cursor() as cur:
        cur.execute(f"set search_path = {SCHEMA}")
        cur.execute(query)
        got = cur.fetchall()
    assert len(got) == len(want)
    for g, w in zip(got, want):
        for a, b in zip(g, w):
            if a is None or b is None:
                assert a is None and b is None, (name, g, w)
            else:
                assert float(a) == pytest.approx(float(b), rel=REL_TOL, abs=0), (name, g, w)
