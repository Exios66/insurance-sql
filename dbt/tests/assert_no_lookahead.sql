-- The estimation input must contain no cell after the valuation year. A failure here
-- would mean the backtest had seen the future it is scored against.

select k.*
from {{ ref('int_reserving__known_cells') }} as k
where k.triangle_source = 'cas'
  and k.accident_year + k.dev_lag - 1 > {{ var('valuation_year') }}
