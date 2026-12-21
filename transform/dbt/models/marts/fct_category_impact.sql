-- Synthèse par type de perturbation : travaux, grève, manifestation, accident…
select
    category,
    bool_or(planned)                                                   as planned,
    max(effect)                                                        as effect,
    count(*)                                                           as disruptions,
    round(avg(duration_min), 1)                                        as avg_duration_min,
    round(avg(announce_lead_min), 1)                                   as avg_announce_lead_min,
    sum(skipped_stops)                                                 as skipped_stops,
    round(avg(extra_delay_s), 1)                                       as avg_extra_delay_s,
    round(sum(skipped_stops)::numeric / nullif(sum(passages_during), 0), 4) as skipped_share
from {{ ref('fct_disruption_impact') }}
group by category
