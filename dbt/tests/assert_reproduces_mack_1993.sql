-- The reference triangle flows through the production models. Its totals must match
-- the figures published in Mack (1993) for the Taylor-Ashe data:
--   total ultimate 53,038,946 and total standard error 2,447,095 (rounded to the unit).

select *
from {{ ref('fct_reserve_estimate') }}
where triangle_id = 'reference:genins'
  and (abs(ultimate - 53038946) > 1 or abs(mack_se - 2447095) > 1)

union all

-- and the reference triangle must actually be there
select *
from {{ ref('fct_reserve_estimate') }}
where (select count(*) from {{ ref('fct_reserve_estimate') }} as r
       where r.triangle_id = 'reference:genins') <> 1
limit 1
