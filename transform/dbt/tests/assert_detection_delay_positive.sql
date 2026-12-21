select disruption_id
from {{ ref('fct_disruption_detection') }}
where detection_delay_min < 0
