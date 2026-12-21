-- Chapter 5's input: every hold-out policy priced by each rating plan, all fitted on
-- the training sample only.
--   minimum_bias          all seven factors, chapter 6's relativities
--   one_way:<factor>      one factor alone: its level's training frequency
--   flat                  no rating at all: the overall training frequency (a control;
--                         its Gini must be exactly zero)

with holdout as (
    select policy_id, exposure, claim_count
    from {{ ref('int_pricing__policies') }}
    where sample = 'holdout'
),

holdout_levels as (
    select f.policy_id, f.factor, f.level
    from {{ ref('int_pricing__policy_factors') }} as f
    inner join holdout using (policy_id)
),

relativities as (
    select * from {{ ref('fct_pricing__relativities') }}
),

minimum_bias as (
    select
        l.policy_id,
        -- the logs are summed in a fixed order, so that policies in the same rating cell
        -- get the same bits and tie exactly (rounding alone left a cell split whenever its
        -- policies' sums straddled a rounding boundary); rounded so that the last bits of
        -- the relativities do not reach the results
        round(any_value(r.base_frequency) * exp(sum(ln(r.relativity) order by l.factor)), 12)
            as predicted_frequency
    from holdout_levels as l
    inner join relativities as r using (factor, level)
    group by l.policy_id
),

one_way as (
    select l.policy_id, 'one_way:' || l.factor as plan, r.frequency as predicted_frequency
    from holdout_levels as l
    inner join relativities as r using (factor, level)
),

flat as (
    select sum(claim_count) / sum(exposure) as predicted_frequency
    from {{ ref('int_pricing__policies') }}
    where sample = 'train'
),

plans as (
    select policy_id, 'minimum_bias' as plan, predicted_frequency from minimum_bias
    union all
    select policy_id, plan, predicted_frequency from one_way
    union all
    select h.policy_id, 'flat', f.predicted_frequency from holdout as h cross join flat as f
)

select p.plan, p.policy_id, h.exposure, h.claim_count, p.predicted_frequency
from plans as p
inner join holdout as h using (policy_id)
