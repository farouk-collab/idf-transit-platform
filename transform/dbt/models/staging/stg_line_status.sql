select
    line_ref,
    line_name,
    window_start,
    window_end,
    passages,
    served,
    skipped,
    avg_delay_s,
    max_delay_s,
    late_share,
    state,
    state <> 'normal' as is_degraded,
    reason
from {{ source('raw', 'line_status') }}
