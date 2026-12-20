{#
  The ordered Lorenz curve of a rating plan, as a select over `scores` (one row per
  policy: plan, exposure, claim_count, predicted_frequency).

  Policies are sorted from the lowest predicted frequency to the highest; x is the
  cumulative share of exposure and y the cumulative share of claims. Policies with
  the same prediction cannot be told apart by the plan, so they enter as one step:
  the curve is built on the distinct predictions, never on an arbitrary order among
  ties. A plan that ranks risk well keeps y low until late, bowing the curve below
  the diagonal. One row per plan x distinct prediction, with the previous point.
#}
{% macro lorenz_points(scores) %}
    select
        plan,
        predicted_frequency,
        x,
        y,
        coalesce(lag(x) over (partition by plan order by predicted_frequency), 0) as x_previous,
        coalesce(lag(y) over (partition by plan order by predicted_frequency), 0) as y_previous
    from (
        select
            plan,
            predicted_frequency,
            sum(exposure) over w / sum(exposure) over (partition by plan)       as x,
            sum(claims)   over w / sum(claims)   over (partition by plan)       as y
        from (
            select plan, predicted_frequency,
                   sum(exposure) as exposure, sum(claim_count) as claims
            from {{ scores }}
            group by plan, predicted_frequency
        )
        window w as (partition by plan order by predicted_frequency
                     rows between unbounded preceding and current row)
    )
{% endmacro %}
