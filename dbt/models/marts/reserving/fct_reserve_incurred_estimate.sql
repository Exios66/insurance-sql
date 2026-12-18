-- Reported-incurred chain-ladder totals per book, with Mack's standard error including
-- the covariance between accident years (see fct_reserve_estimate for paid).

{{ cl_reserve_estimate(ref('fct_reserve_incurred_by_accident_year'), 'reported') }}
