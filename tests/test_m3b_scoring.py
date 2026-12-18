"""M3b scoring stays on the books and the eligibility the notes fixed."""


def test_exploratory_contrasts_use_the_primary_books(warehouse):
    mack = warehouse.sql("""
        select triangle_id from fct_method_backtest
        where method = 'paid_cl_mack' order by triangle_id""").fetchall()
    for method in ("bf", "cc", "cl_usable"):
        got = warehouse.sql(f"""
            select triangle_id from fct_m3b_backtest
            where method = '{method}' and replicate = 1 order by triangle_id""").fetchall()
        assert got == mack, method
        replicate_2 = warehouse.sql(f"""
            select count(*) from fct_m3b_backtest
            where method = '{method}' and replicate = 2""").fetchall()[0][0]
        assert replicate_2 == len(mack)


def test_incurred_quotes_both_intervals(warehouse):
    counts = dict(warehouse.sql("""
        select interval_shape, count(*) from fct_incurred_backtest group by interval_shape
    """).fetchall())
    # Fixed while writing the notes, before any score: 330 eligible, 288 with a lognormal.
    assert counts == {"lognormal": 288, "normal": 330}


def test_carried_reserve_is_on_the_scored_books(warehouse):
    scored, carried, nonpositive = warehouse.sql("""
        select
            (select count(*) from fct_reserve_backtest where is_scored),
            (select count(*) from fct_carried_backtest),
            (select count(*) from fct_carried_backtest where carried_reserve <= 0)
    """).fetchall()[0]
    assert carried == scored
    assert nonpositive == 3


def test_negative_bulk_is_the_noted_count(warehouse):
    # Scored books, cells known at valuation: the 79 the notes locked.
    n = warehouse.sql("""
        select count(distinct s.triangle_id)
        from stg_cas__triangle_cells s
        join fct_reserve_backtest b
          on b.triangle_id = s.triangle_id and b.is_scored
        where s.bulk_ibnr_reserve < 0 and s.is_known""").fetchall()[0][0]
    assert n == 79
