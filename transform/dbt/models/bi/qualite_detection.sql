select
    {{ effect_label('effect') }}                       as effet,
    disruptions                                        as perturbations_evaluees,
    detected                                           as detectees,
    recall                                             as taux_detection,
    median_detection_delay_min                         as delai_median_min,
    false_alarm_share                                  as part_fausses_alertes
from {{ ref('fct_detection_summary') }}
