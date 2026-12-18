-- Bornhuetter-Ferguson and Cape Cod on the bootstrap's usable draws, as fixed in
-- preregistration/m3b-implementation-notes.md. One row per method, book, replicate and
-- usable draw. Estimation only.
--
-- In each draw, CDF*_k is the product of the draw's factors from lag k to 9 and
-- G*_k = 1 / CDF*_k is the share paid by lag k (G*_10 = 1). Accident year i, latest at
-- lag L_i, has expected ultimate U*_i and expected future increments
-- U*_i (G*_(k+1) - G*_k) for k = L_i .. 9.
--   bf               U*_i = P_i ELR0_i exp(sigma z), one z per draw (stream bf_prior)
--   bf_single_lr     the line's single leave-company-out loss ratio for every year
--   bf_mature_sigma  sigma from the mature accident years only
--   cc               U*_i = P_i ELR*_i, ELR*_i = sum_j d^|i-j| C*_j / sum_j d^|i-j| P_j G*_(L_j),
--                    with the draw's pseudo-diagonal C*_j and decay d = 0.75
--   cc_decay_1       the same with d = 1, the unweighted Cape Cod
-- The sensitivities run on replicate 1 only and reuse their method's streams and z, so
-- they stay paired with it. Process variance: one aggregated gamma pair per draw with
-- the book's phi from the paid chain-ladder fit (macros/odp.sql).

with usable as (
    select * from {{ ref('int_bootstrap__usable_draws') }}
),

shares as (
    select
        f.triangle_id, f.replicate, f.draw, f.dev_lag, f.pseudo_diagonal,
        1 / coalesce(product(f.dev_factor) over (
            partition by f.triangle_id, f.replicate, f.draw order by f.dev_lag desc
            rows between unbounded preceding and current row
        ), 1)                                                            as share_paid
    from {{ ref('int_bootstrap__draw_factors') }} as f
    semi join usable as u
        on u.triangle_id = f.triangle_id and u.replicate = f.replicate and u.draw = f.draw
),

steps as (
    select
        *,
        lead(share_paid) over (
            partition by triangle_id, replicate, draw order by dev_lag
        ) - share_paid                                                   as step
    from shares
),

-- per draw and latest lag L: the share paid at L, and the positive and negative steps
-- of the share paid after it (A and B), so the increments of a year with ultimate U are
-- U * A and -U * B when U >= 0 (and swapped when U < 0)
from_lag as (
    select
        triangle_id, replicate, draw, dev_lag as latest_lag, share_paid, pseudo_diagonal,
        coalesce(sum(greatest(step, 0)) over w, 0)                       as steps_up,
        coalesce(sum(greatest(-step, 0)) over w, 0)                      as steps_down
    from steps
    window w as (
        partition by triangle_id, replicate, draw order by dev_lag desc
        rows between unbounded preceding and current row
    )
),

years as (
    select
        l.triangle_id, l.replicate, l.draw,
        y.accident_year,
        y.latest_lag,
        l.share_paid,
        l.pseudo_diagonal,
        l.steps_up,
        l.steps_down,
        a.premium,
        a.elr0,
        a.elr0_single,
        a.sigma,
        a.sigma_mature
    from from_lag as l
    inner join (
        select triangle_id, accident_year, latest_lag
        from {{ ref('int_bootstrap__fit') }}
        where is_latest
    ) as y on y.triangle_id = l.triangle_id and y.latest_lag = l.latest_lag
    inner join {{ ref('int_bf__apriori') }} as a
        on a.triangle_id = l.triangle_id and a.accident_year = y.accident_year
),

prior_z as (
    select
        triangle_id, replicate, draw,
        sqrt(-2 * ln(rng_uniform(h, 0))) * cos(2 * pi() * rng_uniform(h, 1)) as z
    from (
        select *, rng_hash({{ var('bootstrap_seed') }}, 'bf_prior', triangle_id, replicate, draw, 0) as h
        from usable
    )
),

cape_cod as (
    select
        i.triangle_id, i.replicate, i.draw, i.accident_year,
        sum({{ var('cape_cod_decay') }} ^ abs(i.accident_year - j.accident_year) * j.pseudo_diagonal)
            / sum({{ var('cape_cod_decay') }} ^ abs(i.accident_year - j.accident_year) * j.premium * j.share_paid)
                                                                         as elr_decay,
        sum(j.pseudo_diagonal) / sum(j.premium * j.share_paid)           as elr_unweighted
    from years as i
    inner join years as j
        on j.triangle_id = i.triangle_id and j.replicate = i.replicate and j.draw = i.draw
    group by i.triangle_id, i.replicate, i.draw, i.accident_year
),

ultimates as (
    select y.*, 'bf' as method, 'bf' as family,
           y.premium * y.elr0 * exp(y.sigma * z.z) as expected_ultimate
    from years as y
    inner join prior_z as z on z.triangle_id = y.triangle_id and z.replicate = y.replicate and z.draw = y.draw
    union all
    select y.*, 'bf_single_lr', 'bf', y.premium * y.elr0_single * exp(y.sigma * z.z)
    from years as y
    inner join prior_z as z on z.triangle_id = y.triangle_id and z.replicate = y.replicate and z.draw = y.draw
    where y.replicate = 1 and y.elr0_single is not null
    union all
    select y.*, 'bf_mature_sigma', 'bf', y.premium * y.elr0 * exp(y.sigma_mature * z.z)
    from years as y
    inner join prior_z as z on z.triangle_id = y.triangle_id and z.replicate = y.replicate and z.draw = y.draw
    where y.replicate = 1
    union all
    select y.*, 'cc', 'cc', y.premium * c.elr_decay
    from years as y
    inner join cape_cod as c
        on c.triangle_id = y.triangle_id and c.replicate = y.replicate
       and c.draw = y.draw and c.accident_year = y.accident_year
    union all
    select y.*, 'cc_decay_1', 'cc', y.premium * c.elr_unweighted
    from years as y
    inner join cape_cod as c
        on c.triangle_id = y.triangle_id and c.replicate = y.replicate
       and c.draw = y.draw and c.accident_year = y.accident_year
    where y.replicate = 1
),

draws as (
    select
        u.method, u.triangle_id, u.replicate, u.draw,
        any_value(u.family) || '_pos'                                    as pos_stream,
        any_value(u.family) || '_neg'                                    as neg_stream,
        sum(greatest(u.expected_ultimate, 0) * u.steps_up
            + greatest(-u.expected_ultimate, 0) * u.steps_down)          as positive_increments,
        sum(greatest(u.expected_ultimate, 0) * u.steps_down
            + greatest(-u.expected_ultimate, 0) * u.steps_up)            as negative_increments,
        sum(u.expected_ultimate * (1 - u.share_paid))                    as mean_reserve
    from ultimates as u
    group by u.method, u.triangle_id, u.replicate, u.draw
),

with_phi as (
    select d.*, b.phi
    from draws as d inner join {{ ref('int_bootstrap__books') }} as b on b.triangle_id = d.triangle_id
),

{{ odp_gammas('with_phi', ['method', 'triangle_id', 'replicate', 'draw']) }}

select
    d.method,
    d.triangle_id,
    d.replicate,
    d.draw,
    k.usable_rank,
    d.mean_reserve,
    d.positive_increments,
    d.negative_increments,
    case
        when d.phi > 0 then d.phi * (gp.gamma_unit - gn.gamma_unit)
        else d.mean_reserve
    end                                                                  as reserve
from with_phi as d
inner join usable as k on k.triangle_id = d.triangle_id and k.replicate = d.replicate and k.draw = d.draw
left join gammas as gp
    on gp.method = d.method and gp.triangle_id = d.triangle_id and gp.replicate = d.replicate
   and gp.draw = d.draw and gp.stream = d.pos_stream
left join gammas as gn
    on gn.method = d.method and gn.triangle_id = d.triangle_id and gn.replicate = d.replicate
   and gn.draw = d.draw and gn.stream = d.neg_stream
