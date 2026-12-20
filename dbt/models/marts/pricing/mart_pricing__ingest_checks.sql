-- What the raw freMTPL2 files hold, and every place they disagree with themselves:
-- the caps applied in int_pricing__policies and the claim amounts that cannot be
-- matched one-to-one to a policy's claim count. One row.
--
-- Sums of doubles depend on the order the threads add them in, enough to move the
-- sixth decimal of a total this large between builds: the amounts (whole cents) are
-- summed as decimals, exactly, and the exposures in policy order.

with policies as (
    select * from {{ ref('stg_fremtpl__policies') }}
),

amounts as (
    select * from {{ ref('stg_fremtpl__claim_amounts') }}
),

amount_counts as (
    select policy_id, count(*) as n_amounts from amounts group by policy_id
),

priced as (
    select * from {{ ref('int_pricing__policies') }}
)

select
    (select count(*) from policies)                                       as policies,
    (select sum(exposure_reported order by policy_id) from policies)      as exposure_reported,
    (select sum(claim_count_reported) from policies)                      as claims_reported,
    (select count(*) from amounts)                                        as claim_amounts,
    (select sum(claim_amount::decimal(18, 2))::double from amounts)       as claim_amount_total,
    (select count(*) from policies where exposure_reported > 1)           as policies_exposure_capped,
    (select count(*) from policies
      where claim_count_reported > {{ var('pricing_max_claim_count') }})  as policies_claim_count_capped,
    (select max(claim_count_reported) from policies)                      as max_claim_count_reported,
    (select count(*) from amounts anti join policies using (policy_id))   as claim_amounts_without_policy,
    (select count(*) from policies as p left join amount_counts as a using (policy_id)
      where p.claim_count_reported > 0 and a.policy_id is null)          as policies_with_claims_without_amounts,
    (select sum(exposure order by policy_id) from priced)                 as exposure,
    (select sum(claim_count) from priced)                                 as claims,
    (select count(*) from priced where sample = 'train')                  as train_policies,
    (select count(*) from priced where sample = 'holdout')                as holdout_policies,
    (select sum(exposure order by policy_id) from priced
      where sample = 'holdout')                                          as holdout_exposure
