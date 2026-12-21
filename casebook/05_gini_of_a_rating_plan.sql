-- Chapter 5. How well does a rating plan rank risk?
-- Reads: pricing_holdout_scores
-- Every hold-out policy is priced by each plan (all fitted on the training sample).
-- Sorting policies from the lowest predicted frequency to the highest, the ordered
-- Lorenz curve plots the cumulative share of exposure (x) against the cumulative
-- share of claims (y), with cumulative window sums. Policies with the same prediction
-- enter as one step, so ties are never broken arbitrarily. The Gini index is twice
-- the area between the diagonal and the curve: 1 - 2 * (area under it), summed as
-- trapezoids. 0 means no ranking at all; the flat plan is a control and must give 0.

with steps as (
    select plan, predicted_frequency,
           sum(exposure) as exposure, sum(claim_count) as claims
    from pricing_holdout_scores
    group by plan, predicted_frequency
),

curve as (
    select
        plan,
        predicted_frequency,
        sum(exposure) over w / sum(exposure) over (partition by plan) as x,
        sum(claims)   over w / sum(claims)   over (partition by plan) as y
    from steps
    window w as (partition by plan order by predicted_frequency
                 rows between unbounded preceding and current row)
),

trapezoids as (
    select
        plan,
        x, y,
        coalesce(lag(x) over (partition by plan order by predicted_frequency), 0) as x_previous,
        coalesce(lag(y) over (partition by plan order by predicted_frequency), 0) as y_previous
    from curve
),

gini as (
    select plan,
           -- rounded to 12 places, so the result does not depend on summation order
           round(1 - 2 * sum((x - x_previous) * (y + y_previous) / 2), 12) as gini,
           count(*)                                                       as distinct_predictions
    from trapezoids
    group by plan
),

fit as (
    select
        plan,
        count(*)                            as policies,
        sum(exposure)                       as exposure,
        sum(claim_count)                    as claims,
        sum(exposure * predicted_frequency) as predicted_claims,
        -- Poisson deviance: lower is better; it judges the level as well as the order
        2 * sum(
            case when claim_count > 0
                 then claim_count * ln(claim_count / (exposure * predicted_frequency))
                 else 0 end
            - (claim_count - exposure * predicted_frequency)
        )                                   as poisson_deviance
    from pricing_holdout_scores
    group by plan
)

select
    f.plan,
    f.policies,
    f.exposure,
    f.claims,
    f.predicted_claims,
    f.poisson_deviance,
    g.gini,
    g.distinct_predictions
from fit as f
inner join gini as g using (plan)
order by g.gini desc, f.plan asc
