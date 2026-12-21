-- Chapter 6. Multiplicative relativities without a GLM library.
-- Reads: pricing_policies
-- Bailey's minimum-bias method (Bailey 1963) asks that, for every level of every
-- factor, the claims the plan predicts equal the claims observed:
--
--   sum over cells at level l of  exposure * base * prod_j r_j  =  observed claims
--
-- Solving that for one factor's r, with the others held fixed, gives the update
--
--   r_f(l) = claims(l) / sum over cells at level l of exposure * prod_{j != f} r_j
--
-- applied to one factor per step, in turn, as a RECURSIVE CTE: 30 full passes over
-- the seven factors. These balance equations are the score equations of a Poisson GLM
-- with a log link and a log(exposure) offset, so the fixed point is the GLM's maximum
-- likelihood fit (the warehouse's tests check it against statsmodels).
-- Fitted on the training sample's rating cells; each factor is then expressed
-- relative to its base level, the level with the most exposure.

with recursive cells as (
    -- a Poisson model with these factors depends on the data only through these sums
    select
        row_number() over (order by area, vehicle_power, vehicle_age, driver_age,
                                    bonus_malus, vehicle_brand, fuel) as cell_id,
        area, vehicle_power, vehicle_age, driver_age, bonus_malus, vehicle_brand, fuel,
        sum(exposure)    as exposure,
        sum(claim_count) as claim_count
    from pricing_policies
    where sample = 'train'
    group by area, vehicle_power, vehicle_age, driver_age, bonus_malus, vehicle_brand, fuel
),

cell_levels as materialized (
    unpivot (select cell_id, exposure, claim_count, area, vehicle_power, vehicle_age,
                    driver_age, bonus_malus, vehicle_brand, fuel from cells)
    on area, vehicle_power, vehicle_age, driver_age, bonus_malus, vehicle_brand, fuel
    into name factor value level
),

factor_order as (
    -- step s updates factor number s mod 7
    select factor,
           row_number() over (order by factor) - 1 as factor_index,
           count(*) over ()                         as n_factors
    from (select distinct factor from cell_levels)
),

cell_levels_indexed as materialized (
    select c.*, f.factor_index, f.n_factors
    from cell_levels as c
    inner join factor_order as f using (factor)
),

bailey (step, factor, level, relativity) as (
    -- start every relativity at 1
    select 0, factor, level, 1.0::double
    from (select distinct factor, level from cell_levels)

    union all

    select
        r.step + 1,
        r.factor,
        r.level,
        coalesce(u.relativity, r.relativity)
    from bailey as r
    -- the two subqueries read the recursive CTE, so they cannot be CTEs of their own
    left join (  -- noqa: ST05
        -- the update for the factor whose turn it is
        select c.factor, c.level,
               sum(c.claim_count) / sum(c.exposure * p.product / mine.relativity) as relativity
        from cell_levels_indexed as c
        inner join (  -- noqa: ST05
            -- each cell's current product of relativities over all factors
            select cl.cell_id, exp(sum(ln(b.relativity))) as product
            from cell_levels as cl
            inner join bailey as b using (factor, level)
            group by cl.cell_id
        ) as p using (cell_id)
        inner join bailey as mine using (factor, level)
        where c.factor_index = mine.step % c.n_factors
        group by c.factor, c.level
    ) as u using (factor, level)
    where r.step < 30 * (select max(fo.n_factors) from factor_order as fo)
),

history as materialized (
    select * from bailey
),

final as (
    select h.factor, h.level, h.relativity
    from history as h
    where h.step = (select max(all_steps.step) from history as all_steps)
),

level_experience as (
    select factor, level,
           sum(exposure)                    as exposure,
           sum(claim_count)                 as claims,
           sum(claim_count) / sum(exposure) as frequency
    from cell_levels
    group by factor, level
),

base_levels as (
    select factor, level as base_level
    from level_experience
    qualify row_number() over (partition by factor order by exposure desc, level asc) = 1
),

base as (
    -- predicted frequency for a policy at every base level
    select exp(sum(ln(f.relativity))) as base_frequency
    from final as f
    inner join base_levels as b on f.factor = b.factor and f.level = b.base_level
)

select
    f.factor,
    f.level,
    b.base_level,
    e.exposure,
    e.claims,
    e.frequency,
    e.frequency / be.frequency    as one_way_relativity,
    f.relativity / fb.relativity  as relativity,
    base.base_frequency
from final as f
inner join base_levels as b using (factor)
inner join final as fb on f.factor = fb.factor and b.base_level = fb.level
inner join level_experience as e on f.factor = e.factor and f.level = e.level
inner join level_experience as be on f.factor = be.factor and b.base_level = be.level
cross join base
order by f.factor, f.level
