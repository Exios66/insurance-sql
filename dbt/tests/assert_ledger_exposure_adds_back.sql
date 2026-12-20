-- Chapter 2's calendar-year split loses and invents nothing: the years add back to the
-- policies' total exposure (to 1e-6 of a car-year).
select
    (select sum(earned_exposure) from {{ ref('mart_ledger__exposure_by_year') }}) as by_year,
    (select sum(exposure) from {{ ref('int_ledger__policies') }})                  as total
where abs(
    (select sum(earned_exposure) from {{ ref('mart_ledger__exposure_by_year') }})
    - (select sum(exposure) from {{ ref('int_ledger__policies') }})
) > 1e-6
