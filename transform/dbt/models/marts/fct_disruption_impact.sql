-- Impact réel de chaque perturbation, comparé au fonctionnement normal de la même ligne.
with passages as (
    select * from {{ ref('int_passages_enriched') }}
),

baseline as (
    -- Retard habituel de la ligne hors perturbation.
    select line_ref, avg(delay_s) filter (where is_served) as baseline_delay_s
    from passages
    where active_disruption_id is null
    group by line_ref
),

during as (
    select
        active_disruption_id                                           as disruption_id,
        count(*)                                                       as passages,
        count(*) filter (where not is_served)                          as skipped,
        avg(delay_s) filter (where is_served)                          as avg_delay_s,
        count(distinct trip_id)                                        as trips
    from passages
    where active_disruption_id is not null
    group by active_disruption_id
)

select
    d.disruption_id,
    d.line_ref,
    d.category,
    d.planned,
    d.effect,
    d.severity,
    d.started_at,
    d.ended_at,
    d.is_closed,
    round(d.duration_min::numeric, 1)                                  as duration_min,
    round(d.announce_lead_min::numeric, 1)                             as announce_lead_min,
    coalesce(g.passages, 0)                                            as passages_during,
    coalesce(g.trips, 0)                                               as trips_during,
    coalesce(g.skipped, 0)                                             as skipped_stops,
    round(g.avg_delay_s::numeric, 1)                                   as avg_delay_during_s,
    round(b.baseline_delay_s::numeric, 1)                              as baseline_delay_s,
    round((g.avg_delay_s - b.baseline_delay_s)::numeric, 1)            as extra_delay_s
from {{ ref('stg_disruptions') }} d
left join during g using (disruption_id)
left join baseline b using (line_ref)
