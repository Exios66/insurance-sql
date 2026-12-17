-- The Bornhuetter-Ferguson a priori for every CAS book that passes every quality rule
-- (BF and Cape Cod need a positive premium; the scored books are among these), per
-- accident year, as fixed in preregistration/m3b-implementation-notes.md. Estimation only: it reads the
-- paid chain-ladder ultimates fitted on known cells, and premium from known cells.
--
--   ELR0  the median, over books in the same line that pass every quality rule and
--         belong to another company, of chain-ladder ultimate / premium for that
--         accident year. If none qualifies, the median over every line's other books.
--   sigma 1.4826 x the median absolute log residual of the line's qualifying books from
--         their accident year's line median, pooled over accident years. A book whose
--         line has fewer than 10 qualifying books from other companies uses the same
--         statistic pooled over all lines.
-- Sensitivities: a single line loss ratio (the median of each other book's
-- sum of ultimates / sum of premium), and sigma from the mature accident years only.

with premium as (
    select
        triangle_id,
        accident_year,
        -- net earned premium is constant within an accident year; lag 1 is always known
        arg_min(premium_net, dev_lag)                                   as premium
    from {{ ref('stg_cas__triangle_cells') }}
    where is_known
    group by triangle_id, accident_year
),

books as (
    select q.triangle_id, c.company_code, c.lob, q.passes_quality
    from {{ ref('int_quality__triangle_rules') }} as q
    inner join (
        select triangle_id, any_value(company_code) as company_code, any_value(lob) as lob
        from {{ ref('stg_cas__triangle_cells') }}
        group by triangle_id
    ) as c on c.triangle_id = q.triangle_id
),

-- the peer pool: chain-ladder loss ratios of books that pass every quality rule
pool as (
    select
        b.triangle_id, b.company_code, b.lob, u.accident_year,
        u.ultimate, p.premium,
        u.ultimate / p.premium                                          as loss_ratio
    from books as b
    inner join {{ ref('fct_reserve_by_accident_year') }} as u on u.triangle_id = b.triangle_id
    inner join premium as p on p.triangle_id = b.triangle_id and p.accident_year = u.accident_year
    where b.passes_quality
),

line_medians as (
    select lob, accident_year, median(loss_ratio) as line_median
    from pool
    group by lob, accident_year
),

residuals as (
    select
        p.lob,
        p.accident_year,
        abs(ln(p.loss_ratio) - ln(m.line_median))                       as abs_log_residual
    from pool as p
    inner join line_medians as m on m.lob = p.lob and m.accident_year = p.accident_year
),

sigmas as (
    select
        lob,
        1.4826 * median(abs_log_residual)                               as sigma_line,
        1.4826 * median(abs_log_residual)
            filter (where accident_year <= {{ var('bf_mature_last_year') }}) as sigma_mature
    from residuals
    group by lob
),

sigma_all as (
    select 1.4826 * median(abs_log_residual) as sigma_all from residuals
),

-- each book's line loss ratio over all accident years, for the single-ratio sensitivity
pool_totals as (
    select triangle_id, any_value(company_code) as company_code, any_value(lob) as lob,
           sum(ultimate) / sum(premium) as total_loss_ratio
    from pool
    group by triangle_id
),

targets as (
    select b.triangle_id, b.company_code, b.lob, p.accident_year, p.premium
    from books as b
    inner join premium as p on p.triangle_id = b.triangle_id
    where b.passes_quality
),

others as (
    select
        t.triangle_id,
        count(distinct o.triangle_id)                                   as n_other_books
    from targets as t
    left join pool_totals as o
        on o.lob = t.lob and o.company_code <> t.company_code
    group by t.triangle_id
),

in_line as (
    select t.triangle_id, t.accident_year, median(o.loss_ratio) as elr0
    from targets as t
    inner join pool as o
        on o.lob = t.lob and o.accident_year = t.accident_year and o.company_code <> t.company_code
    group by t.triangle_id, t.accident_year
),

all_lines as (
    select t.triangle_id, t.accident_year, median(o.loss_ratio) as elr0
    from targets as t
    inner join pool as o
        on o.accident_year = t.accident_year and o.company_code <> t.company_code
    group by t.triangle_id, t.accident_year
),

single as (
    select t.triangle_id, median(o.total_loss_ratio) as elr0_single
    from (select distinct triangle_id, company_code, lob from targets) as t
    inner join pool_totals as o on o.lob = t.lob and o.company_code <> t.company_code
    group by t.triangle_id
)

select
    t.triangle_id,
    t.lob,
    t.accident_year,
    t.premium,
    coalesce(l.elr0, a.elr0)                                            as elr0,
    l.elr0 is null                                                      as uses_all_lines_median,
    s1.elr0_single,
    n.n_other_books,
    n.n_other_books < {{ var('bf_min_other_books') }}                   as uses_pooled_sigma,
    case when n.n_other_books < {{ var('bf_min_other_books') }}
         then sa.sigma_all else sg.sigma_line end                       as sigma,
    sg.sigma_mature
from targets as t
inner join others as n on n.triangle_id = t.triangle_id
left join in_line as l on l.triangle_id = t.triangle_id and l.accident_year = t.accident_year
left join all_lines as a on a.triangle_id = t.triangle_id and a.accident_year = t.accident_year
left join single as s1 on s1.triangle_id = t.triangle_id
left join sigmas as sg on sg.lob = t.lob
cross join sigma_all as sa
