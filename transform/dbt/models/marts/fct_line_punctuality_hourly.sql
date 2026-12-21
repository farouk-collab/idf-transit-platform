-- Ponctualité par ligne et par heure : l'indicateur suivi par les exploitants.
select
    line_ref,
    max(line_name)                                                     as line_name,
    max(mode)                                                          as mode,
    service_date,
    hour_paris,
    bool_or(is_rush)                                                   as is_rush,
    count(*)                                                           as passages,
    count(*) filter (where is_served)                                  as served,
    count(*) filter (where not is_served)                              as skipped,
    round(avg(delay_s) filter (where is_served), 1)                    as avg_delay_s,
    percentile_cont(0.9) within group (order by delay_s) filter (where is_served) as p90_delay_s,
    round(avg(case when is_late then 0.0 else 1.0 end) filter (where is_served), 4) as on_time_rate,
    round(count(*) filter (where is_served)::numeric / nullif(count(*), 0), 4)  as service_rate,
    count(distinct active_disruption_id)                               as disruptions
from {{ ref('int_passages_enriched') }}
group by line_ref, service_date, hour_paris
