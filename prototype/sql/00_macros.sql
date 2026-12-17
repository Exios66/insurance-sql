-- 00_macros.sql
-- Reusable scalar macros. DuckDB has no built-in normal CDF, so we write one.

-- Standard normal CDF via the Abramowitz & Stegun 7.1.26 erf approximation
-- (max absolute error ~1.5e-7, more than enough for interval coverage).
create or replace macro erf_approx(x) as (
    sign(x) * (1 - (
        (((((1.061405429 * (1 / (1 + 0.3275911 * abs(x)))
            - 1.453152027) * (1 / (1 + 0.3275911 * abs(x)))
            + 1.421413741) * (1 / (1 + 0.3275911 * abs(x)))
            - 0.284496736) * (1 / (1 + 0.3275911 * abs(x)))
            + 0.254829592) * (1 / (1 + 0.3275911 * abs(x))))
        * exp(-x * x)))
);

create or replace macro norm_cdf(z) as 0.5 * (1 + erf_approx(z / sqrt(2)));

-- Lognormal with a given mean and standard deviation (method of moments):
-- returns P(X <= x). This is how Mack's mean and standard error become an interval.
create or replace macro lognorm_cdf(x, mean, sd) as
    case when x <= 0 then 0.0
         else norm_cdf(
             (ln(x) - (ln(mean) - 0.5 * ln(1 + (sd / mean) ^ 2)))
             / sqrt(ln(1 + (sd / mean) ^ 2)))
    end;
