-- One tidy row per triangle cell, typed and renamed, with the valuation boundary made
-- explicit. A "triangle" is one insurer group's book in one line of business.

with source as (
    select * from {{ source('cas', 'clrd2025') }}
)

select
    lower(trim(lob)) || ':' || cast(grcode as varchar)               as triangle_id,
    cast(grcode as integer)                                          as company_code,
    trim(grname)                                                     as company_name,
    lower(trim(lob))                                                 as lob,
    cast(accidentyear as integer)                                    as accident_year,
    cast(developmentlag as integer)                                  as dev_lag,
    cast(developmentyear as integer)                                 as development_year,
    cast(accidentyear as integer) + cast(developmentlag as integer) - 1 as calendar_year,
    cast(cumpaidloss as double precision)                            as paid_cumulative,
    cast(incurredlosses as double precision)                         as incurred_cumulative,
    cast(bulkloss as double precision)                               as bulk_ibnr_reserve,
    cast(earnedpremdir as double precision)                          as premium_direct,
    cast(earnedpremceded as double precision)                        as premium_ceded,
    cast(earnedpremnet as double precision)                          as premium_net,
    cast(single as integer) = 1                                      as is_single_entity,
    cast(postedreserves2007 as double precision)                     as posted_reserve_2007,
    cast(accidentyear as integer) + cast(developmentlag as integer) - 1
        <= {{ var('valuation_year') }}                               as is_known
from source
