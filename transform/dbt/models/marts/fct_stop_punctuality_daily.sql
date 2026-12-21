-- Points noirs du réseau : ponctualité et suppressions par arrêt et par jour.
select
    stop_id,
    max(stop_name)                                                     as stop_name,
    line_ref,
    max(line_name)                                                     as line_name,
    service_date,
    count(*)                                                           as passages,
    count(*) filter (where not is_served)                              as skipped,
    round(avg(delay_s) filter (where is_served), 1)                    as avg_delay_s,
    round(avg(case when is_late then 0.0 else 1.0 end) filter (where is_served), 4) as on_time_rate
from {{ ref('int_passages_enriched') }}
group by stop_id, line_ref, service_date
