{#
  Statistical helper functions, created in the warehouse before every run.
  DuckDB has no built-in normal CDF, so we define one. On Postgres, postgres__create_udfs
  (below) defines these and the DuckDB built-ins the models use that Postgres lacks.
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

{#
  Postgres (M6b, `make postgres`). The models call the same names as on DuckDB, so the
  model SQL stays one text: each DuckDB built-in that Postgres lacks is defined here,
  with DuckDB's semantics, in the target schema (which the profile puts first on the
  search path). What differs, and why the results still agree, is in DESIGN.md
  section 4 ("Portability").
#}
{% macro postgres__create_udfs() %}
create schema if not exists {{ target.schema }};
set search_path = {{ target.schema }};

-- exp(-x * x) is capped below at exp(-708): Postgres raises an error where exp, or its
-- product with the polynomial, rounds to 0 (below about exp(-745)), and past exp(-708)
-- 1 - (...) rounds to exactly 1 on both engines, so the result is the same double.
create or replace function erf_approx(x double precision) returns double precision
language sql immutable parallel safe as $$
    select sign(x) * (1 - (
        (((((1.061405429 * (1 / (1 + 0.3275911 * abs(x)))
            - 1.453152027) * (1 / (1 + 0.3275911 * abs(x)))
            + 1.421413741) * (1 / (1 + 0.3275911 * abs(x)))
            - 0.284496736) * (1 / (1 + 0.3275911 * abs(x)))
            + 0.254829592) * (1 / (1 + 0.3275911 * abs(x))))
        * exp(-least(x * x, 708))))
$$;

create or replace function norm_cdf(z double precision) returns double precision
language sql immutable parallel safe as $$ select 0.5 * (1 + erf_approx(z / sqrt(2))) $$;

create or replace function lognorm_cdf(x double precision, mean double precision, sd double precision)
returns double precision language sql immutable parallel safe as $$
    select case when x <= 0 then 0.0
                else norm_cdf(
                    (ln(x) - (ln(mean) - 0.5 * ln(1 + (sd / mean) ^ 2)))
                    / sqrt(ln(1 + (sd / mean) ^ 2)))
           end
$$;

create or replace function interval_score(l double precision, u double precision,
                                          y double precision, alpha double precision)
returns double precision language sql immutable parallel safe as $$
    select (u - l)
         + (2.0 / alpha) * greatest(l - y, 0)
         + (2.0 / alpha) * greatest(y - u, 0)
$$;

-- DuckDB's md5_number reads the digest as a little-endian 128-bit integer. Reversing
-- its bytes gives the same integer as a big-endian bit string, so 42-bit field k
-- (bits 86 - 42k and up) starts at position 1 + 42k. The hex digest's bytes are
-- reversed by reversing the string, then swapping each byte's two hex digits back.
-- The key is joined as text, exactly as DuckDB's concat_ws does (no argument here is
-- a double). One expression, so Postgres inlines it into the query.
create or replace function rng_hash(seed bigint, stream text, triangle_id text,
                                    replicate bigint, draw bigint, idx text)
returns bit(128) language sql immutable parallel safe as $$
    select ('x' || regexp_replace(
        reverse(md5(concat_ws('|', seed, stream, triangle_id, replicate, draw, idx))),
        '(.)(.)', '\2\1', 'g'))::bit(128)
$$;

create or replace function rng_hash(seed bigint, stream text, triangle_id text,
                                    replicate bigint, draw bigint, idx bigint)
returns bit(128) language sql immutable parallel safe as $$
    select rng_hash(seed, stream, triangle_id, replicate, draw, idx::text)
$$;

create or replace function rng_uniform(h bit(128), k integer) returns double precision
language sql immutable parallel safe as $$
    select (substring(h from 1 + 42 * k for 42)::bit(42)::bigint::double precision + 0.5)
           / 4398046511104.0
$$;

-- range(a, b): a to b - 1, as DuckDB's table function (its column is also "range").
create or replace function range(a bigint, b bigint) returns setof bigint
language sql immutable parallel safe as $$ select generate_series(a, b - 1) $$;

-- product(x): DuckDB's product aggregate. float8mul is strict, so NULLs are skipped.
create or replace aggregate product(double precision) (
    sfunc = float8mul, stype = double precision, parallel = safe
);

-- median(x) and quantile_cont(x, q): linear interpolation between order statistics,
-- as in DuckDB; usable as window functions too, which percentile_cont is not.
create or replace function ll_quantile_step(state double precision[], x double precision,
                                            q double precision)
returns double precision[] language sql immutable parallel safe as $$
    select case when state is null then array[q, x] else state || x end
$$;

create or replace function ll_quantile_final(state double precision[])
returns double precision language sql immutable parallel safe as $$
    select percentile_cont(state[1]) within group (order by v)
    from unnest(state[2:]) as v
$$;

create or replace function ll_median_step(state double precision[], x double precision)
returns double precision[] language sql immutable parallel safe as $$
    select ll_quantile_step(state, x, 0.5)
$$;

create or replace aggregate quantile_cont(double precision, double precision) (
    sfunc = ll_quantile_step, stype = double precision[], finalfunc = ll_quantile_final
);

create or replace aggregate median(double precision) (
    sfunc = ll_median_step, stype = double precision[], finalfunc = ll_quantile_final
);

-- arg_min(arg, val) and arg_max(arg, val): arg at the smallest or largest val. As in
-- DuckDB, a row whose arg or val is NULL is skipped. Every call orders by a unique key.
create or replace function ll_arg_min_step(state double precision[], arg double precision,
                                           val double precision)
returns double precision[] language sql immutable parallel safe as $$
    select case when arg is null or val is null then state
                when state is null or val < state[2] then array[arg, val]
                else state end
$$;

create or replace function ll_arg_max_step(state double precision[], arg double precision,
                                           val double precision)
returns double precision[] language sql immutable parallel safe as $$
    select case when arg is null or val is null then state
                when state is null or val > state[2] then array[arg, val]
                else state end
$$;

create or replace function ll_arg_final(state double precision[])
returns double precision language sql immutable parallel safe as $$ select state[1] $$;

create or replace aggregate arg_min(double precision, double precision) (
    sfunc = ll_arg_min_step, stype = double precision[], finalfunc = ll_arg_final
);

create or replace aggregate arg_max(double precision, double precision) (
    sfunc = ll_arg_max_step, stype = double precision[], finalfunc = ll_arg_final
);
{% endmacro %}
