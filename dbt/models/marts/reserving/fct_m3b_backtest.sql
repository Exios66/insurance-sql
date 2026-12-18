-- M3b intervals scored against the paid outcome, paid at lag 10 minus paid to date,
-- on the same scored books as the primary contrast. The quantiles are computed in
-- fct_reserve_methods, which reads no outcome; this model only joins it. The
-- contrasts and their wording are fixed in preregistration/m3b-implementation-notes.md.

select
    d.triangle_id,
    s.company_code,
    s.lob,
    d.method,
    d.replicate,
    s.premium_net_total,
    s.actual_reserve,
    d.reserve_p02_5                                                    as lower_95,
    d.reserve_p97_5                                                    as upper_95,
    d.reserve_p25                                                      as lower_50,
    d.reserve_p75                                                      as upper_50,
    s.actual_reserve between d.reserve_p02_5 and d.reserve_p97_5       as covered_95,
    s.actual_reserve between d.reserve_p25 and d.reserve_p75           as covered_50,
    s.actual_reserve > d.reserve_p97_5                                 as above_95,
    s.actual_reserve < d.reserve_p02_5                                 as below_95,
    interval_score(d.reserve_p02_5, d.reserve_p97_5, s.actual_reserve, 0.05) as interval_score_95,
    interval_score(d.reserve_p25, d.reserve_p75, s.actual_reserve, 0.5)      as interval_score_50
from {{ ref('fct_reserve_methods') }} as d
inner join {{ ref('fct_reserve_backtest') }} as s on s.triangle_id = d.triangle_id
where s.is_scored
