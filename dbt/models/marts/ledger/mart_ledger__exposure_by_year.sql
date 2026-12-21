-- Chapter 2. How much exposure did the policies earn in each calendar year?
-- A calendar-year spine from generate_series, range-joined to the policy terms they
-- overlap. Each policy's exposure is earned pro rata to days, so a term that crosses
-- 31 December splits between the two years, and the years add back to the whole.
-- The terms' dates are SYNTHETIC (the exposures are real).

with years as (
    select
        y as calendar_year,
        make_date(y, 1, 1)     as year_start,
        make_date(y + 1, 1, 1) as year_end
    from generate_series(
        (select year(min(start_date)) from {{ ref('int_ledger__policies') }}),
        (select year(max(end_date) - 1) from {{ ref('int_ledger__policies') }})
    ) as t(y)
),

in_year as (
    select
        y.calendar_year,
        p.policy_id,
        p.exposure,
        p.term_days,
        least(p.end_date, y.year_end) - greatest(p.start_date, y.year_start) as days_in_year
    from years as y
    inner join {{ ref('int_ledger__policies') }} as p
      on y.year_end > p.start_date
     and y.year_start < p.end_date
)

select
    calendar_year,
    count(*)                                        as policies_in_force,
    count(*) filter (where days_in_year = term_days) as policies_wholly_in_year,
    -- rounded so that it reads the same on every platform (and in the unit test)
    round(sum(exposure * days_in_year / term_days), 12) as earned_exposure
from in_year
group by calendar_year
order by calendar_year
