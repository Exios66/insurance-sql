-- Chapter 5: how well does each plan rank risk on policies it never saw?
-- The Gini index is twice the area between the diagonal and the ordered Lorenz curve
-- (macros/lorenz.sql): 1 - 2 * (area under the curve), the area summed as trapezoids.
-- 0 means no ranking at all; higher means the plan's cheapest policies really do
-- claim less. Also per plan: predicted against actual claims, and Poisson deviance
-- (lower is better), which measures the level of the predictions as well as the order.

with scores as (
    select * from {{ ref('fct_pricing__holdout_scores') }}
),

curve as (
    {{ lorenz_points(ref('fct_pricing__holdout_scores')) }}
),

gini as (
    select plan,
           -- rounded to 12 places, so the result does not depend on summation order
           round(1 - 2 * sum((x - x_previous) * (y + y_previous) / 2), 12) as gini,
           count(*)                                               as distinct_predictions
    from curve
    group by plan
),

fit as (
    select
        plan,
        count(*)                                     as policies,
        sum(exposure)                                as exposure,
        sum(claim_count)                             as claims,
        sum(exposure * predicted_frequency)          as predicted_claims,
        2 * sum(
            case when claim_count > 0
                 then claim_count * ln(claim_count / (exposure * predicted_frequency))
                 else 0 end
            - (claim_count - exposure * predicted_frequency)
        )                                            as poisson_deviance
    from scores
    group by plan
)

select
    f.plan,
    case when f.plan like 'one_way:%' then substr(f.plan, 9) end as factor,
    f.policies,
    f.exposure,
    f.claims,
    f.predicted_claims,
    f.poisson_deviance,
    g.gini,
    g.distinct_predictions
from fit as f
inner join gini as g using (plan)
