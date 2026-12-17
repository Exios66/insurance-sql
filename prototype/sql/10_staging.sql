-- 10_staging.sql
-- Raw CAS Loss Reserve Database (2025 edition: Schedule P, accident years 1998-2007,
-- developed to 2016) -> one tidy row per triangle cell, with the evaluation boundary
-- made explicit. Everything at or before calendar year 2007 was "known" on
-- 31 Dec 2007; everything after is the future we score against.

create or replace table stg_cells as
select
    lob || ':' || grcode::varchar                    as tri_id,
    grcode,
    trim(grname)                                     as company,
    lob,
    accidentyear                                     as ay,
    developmentlag                                   as lag,
    accidentyear + developmentlag - 1                as cal_year,
    cumpaidloss::double                              as paid_cum,
    incurredlosses::double                           as incurred_cum,
    earnedpremnet::double                            as premium_net,
    (accidentyear + developmentlag - 1) <= 2007      as is_known
from read_csv_auto('data/clrd2025.csv', header = true);
