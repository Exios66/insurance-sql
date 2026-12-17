{#
  Statistical helper functions, created in the warehouse before every run.
  DuckDB has no built-in normal CDF, so we define one. The dispatch seam is where a
  Postgres implementation (CREATE FUNCTION ... LANGUAGE sql) will plug in later.
#}
{% macro create_udfs() %}
  {{ return(adapter.dispatch('create_udfs', 'loss_ledger')()) }}
{% endmacro %}

{% macro duckdb__create_udfs() %}
-- erf via Abramowitz & Stegun 7.1.26 (max absolute error 1.5e-7).
create or replace macro erf_approx(x) as (
    sign(x) * (1 - (
        (((((1.061405429 * (1 / (1 + 0.3275911 * abs(x)))
            - 1.453152027) * (1 / (1 + 0.3275911 * abs(x)))
            + 1.421413741) * (1 / (1 + 0.3275911 * abs(x)))
            - 0.284496736) * (1 / (1 + 0.3275911 * abs(x)))
            + 0.254829592) * (1 / (1 + 0.3275911 * abs(x))))
        * exp(-x * x)))
);

-- Standard normal CDF.
create or replace macro norm_cdf(z) as 0.5 * (1 + erf_approx(z / sqrt(2)));

-- P(X <= x) for a lognormal with the given mean and standard deviation, fitted by
-- the method of moments. This is how Mack's estimate and standard error become a
-- predictive distribution for the reserve.
create or replace macro lognorm_cdf(x, mean, sd) as
    case when x <= 0 then 0.0
         else norm_cdf(
             (ln(x) - (ln(mean) - 0.5 * ln(1 + (sd / mean) ^ 2)))
             / sqrt(ln(1 + (sd / mean) ^ 2)))
    end;
{% endmacro %}
