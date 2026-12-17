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

-- Interval score of a central (1 - alpha) interval [l, u] for outcome y (Gneiting &
-- Raftery 2007, section 6.2): its width, plus 2/alpha times any distance by which y
-- falls outside. Lower is better; it rewards coverage and charges for width.
create or replace macro interval_score(l, u, y, alpha) as
    (u - l)
    + (2.0 / alpha) * greatest(l - y, 0)
    + (2.0 / alpha) * greatest(y - u, 0);

-- Reproducible random numbers for the ODP bootstrap, with no session state: every
-- uniform is a pure function of a key. md5_number reads the 128-bit digest of the
-- '|'-joined key as a little-endian integer; rng_uniform takes 42-bit field k
-- (0, 1 or 2) of it and maps it to (0, 1). tests/odp_reference.py does the same in
-- Python, and the test suite checks that the two agree draw for draw.
create or replace macro rng_hash(seed, stream, triangle_id, replicate, draw, idx) as
    md5_number(concat_ws('|', seed, stream, triangle_id, replicate, draw, idx));

create or replace macro rng_uniform(h, k) as
    (((h >> (86 - 42 * k)::uhugeint) & 4398046511103::uhugeint)::double + 0.5)
    / 4398046511104.0;
{% endmacro %}
