-- Triangle totals. Accident years share estimated factors, so their errors are
-- correlated; Mack's total MSE adds, for each year i,
--   ultimate_i * (sum of ultimates of younger years) * covariance_weight_i.

{{ cl_reserve_estimate(ref('fct_reserve_by_accident_year'), 'paid') }}
