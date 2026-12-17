-- 30_chain_ladder_mack.sql
-- Chain-ladder reserving and Mack (1993) standard errors in pure SQL.
-- Input:  view tri_known(tri_id, ay, lag, c) holding only the cells known at evaluation,
--         ten accident years by ten development lags (lag 1..10).
-- Output: tables cl_factors, cl_by_ay, cl_by_triangle.

-- 1. Link ratios: each known cell paired with the next lag of the same accident year.
create or replace temp view links as
select a.tri_id, a.ay, a.lag as k, a.c as c_k, b.c as c_k1
from tri_known a
join tri_known b
  on b.tri_id = a.tri_id and b.ay = a.ay and b.lag = a.lag + 1;

-- 2. Volume-weighted development factors f_k and Mack's sigma^2_k.
create or replace table cl_factors as
with f as (
    select tri_id, k,
           sum(c_k1) / sum(c_k) as f,
           sum(c_k)             as s_k,      -- Mack's S_k: sum of C_jk over j with C_j,k+1 known
           count(*)             as n_k
    from links group by tri_id, k
),
sig as (
    select f.tri_id, f.k, f.f, f.s_k, f.n_k,
           case when f.n_k > 1
                then sum(l.c_k * (l.c_k1 / l.c_k - f.f) ^ 2) / (f.n_k - 1) end as sigma2
    from f join links l using (tri_id, k)
    group by f.tri_id, f.k, f.f, f.s_k, f.n_k
),
-- Mack's extrapolation for the last factor, which has a single observation:
-- sigma2_{I-1} = min(sigma2_{I-2}^2 / sigma2_{I-3}, sigma2_{I-3}, sigma2_{I-2})
filled as (
    select *,
        coalesce(sigma2, least(
            lag(sigma2, 1) over w ^ 2 / nullif(lag(sigma2, 2) over w, 0),
            lag(sigma2, 2) over w,
            lag(sigma2, 1) over w)) as sigma2_f
    from sig
    window w as (partition by tri_id order by k)
)
select tri_id, k, f, s_k, n_k, coalesce(sigma2_f, 0) as sigma2,
       -- cumulative development factor to ultimate: product of f_j for j >= k
       exp(sum(ln(f)) over (partition by tri_id order by k desc
                            rows between unbounded preceding and current row)) as cdf
from filled;

-- 3. Latest diagonal and projected ultimate per accident year.
create or replace table cl_by_ay as
with latest as (
    select tri_id, ay, arg_max(c, lag) as c_latest, max(lag) as lag_latest
    from tri_known group by tri_id, ay
),
proj as (  -- every future development step k for each accident year
    select l.tri_id, l.ay, l.c_latest, l.lag_latest, fac.k, fac.f, fac.s_k, fac.sigma2,
           l.c_latest * coalesce(cdf_latest.cdf, 1) / fac.cdf as c_hat_k   -- projected C_ik
    from latest l
    left join cl_factors cdf_latest
           on cdf_latest.tri_id = l.tri_id and cdf_latest.k = l.lag_latest
    join cl_factors fac
           on fac.tri_id = l.tri_id and fac.k >= l.lag_latest
)
select l.tri_id, l.ay, l.c_latest, l.lag_latest,
       l.c_latest * coalesce(cdf.cdf, 1)                       as ultimate,
       l.c_latest * coalesce(cdf.cdf, 1) - l.c_latest          as reserve,
       -- Mack process + parameter MSE for this accident year
       (l.c_latest * coalesce(cdf.cdf, 1)) ^ 2
         * coalesce((select sum(p.sigma2 / p.f ^ 2 * (1 / p.c_hat_k + 1 / p.s_k))
                     from proj p where p.tri_id = l.tri_id and p.ay = l.ay), 0) as mse,
       -- the piece of the covariance term that belongs to this accident year
       coalesce((select sum(2 * p.sigma2 / p.f ^ 2 / p.s_k)
                 from proj p where p.tri_id = l.tri_id and p.ay = l.ay), 0)    as cov_weight
from latest l
left join cl_factors cdf on cdf.tri_id = l.tri_id and cdf.k = l.lag_latest;

-- 4. Triangle totals. Accident years share the same estimated factors, so their errors
--    correlate: Mack's total MSE adds ult_i * sum(ult_j, j younger than i) * cov_weight_i.
create or replace table cl_by_triangle as
select tri_id,
       sum(c_latest)  as paid_to_date,
       sum(ultimate)  as ultimate,
       sum(reserve)   as reserve,
       sqrt(sum(mse) + sum(ultimate * younger_ult * cov_weight)) as mack_se
from (
    select *,
           coalesce(sum(ultimate) over (partition by tri_id order by ay desc
                    rows between unbounded preceding and 1 preceding), 0) as younger_ult
    from cl_by_ay
)
group by tri_id;
