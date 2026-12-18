"""The build comparison must not call two different warehouses the same."""
import duckdb

from compare_builds import compare


def _db(path, sql):
    con = duckdb.connect(str(path))
    con.sql(sql)
    con.close()


def test_a_type_change_is_a_difference(tmp_path):
    base, new = tmp_path / "base.duckdb", tmp_path / "new.duckdb"
    _db(base, "create table t as select 1::integer as flag")
    _db(new, "create table t as select true as flag")
    assert compare(str(base), str(new)) == 1


def test_rows_are_not_paired_by_float_order(tmp_path):
    """Same exact key, floats within tolerance, but a float sort would swap the rows."""
    base, new = tmp_path / "base.duckdb", tmp_path / "new.duckdb"
    _db(base, """
        create table t as
        select id, a::double as a, b::double as b
        from (values ('k', 0.0, 0.0), ('k', 5e-10, 100.0)) v(id, a, b)
    """)
    _db(new, """
        create table t as
        select id, a::double as a, b::double as b
        from (values ('k', 5e-10, 0.0), ('k', 0.0, 100.0)) v(id, a, b)
    """)
    assert compare(str(base), str(new)) == 0


def test_a_quoted_name_is_read(tmp_path):
    base, new = tmp_path / "base.duckdb", tmp_path / "new.duckdb"
    sql = 'create table "claim\'s ledger" as select 1 as "paid ""net"""'
    _db(base, sql)
    _db(new, sql)
    assert compare(str(base), str(new)) == 0


def test_a_row_count_difference_is_a_difference(tmp_path):
    base, new = tmp_path / "base.duckdb", tmp_path / "new.duckdb"
    _db(base, "create table t as select * from (values (1), (2)) v(id)")
    _db(new, "create table t as select 1 as id")
    assert compare(str(base), str(new)) == 1


def test_a_key_group_can_span_fetch_batches(tmp_path):
    """One exact key with more rows than a fetch batch, paired within tolerance."""
    from compare_builds import FETCH_ROWS

    n = FETCH_ROWS + 25
    base, new = tmp_path / "base.duckdb", tmp_path / "new.duckdb"
    # Each value matches only its counterpart, 1e-12 away. The new build stores the
    # same key in reverse order, so a group split at the batch boundary would not pair.
    _db(base, f"""
        create table t as
        select 'k' as id, i::double as x
        from range({n}) as r(i)
    """)
    _db(new, f"""
        create table t as
        select 'k' as id, ({n} - 1 - i)::double + 1e-12 as x
        from range({n}) as r(i)
    """)
    assert compare(str(base), str(new)) == 0
