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
