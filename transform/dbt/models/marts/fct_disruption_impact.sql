-- Impact réel de chaque perturbation, comparé au fonctionnement normal de la même ligne.
with passages as (
    select * from {{ ref('int_passages_enriched') }}
),

baseline as (
    -- Retard habituel de la ligne hors perturbation, à la même heure de la journée :
    -- comparer une grève de nuit à la moyenne de toute la journée (pointes comprises) la ferait
    -- paraître « bénéfique ».
    select line_ref, hour_paris, avg(delay_s) filter (where is_served) as baseline_delay_s
    from passages
    where active_disruption_id is null
    group by line_ref, hour_paris
),

during as (
    -- Écart de chaque passage perturbé à la référence de sa ligne et de son heure.
    select
        p.active_disruption_id                                         as disruption_id,
        count(*)                                                       as passages,
        count(*) filter (where not p.is_served)                        as skipped,
        avg(p.delay_s) filter (where p.is_served)                      as avg_delay_s,
        avg(b.baseline_delay_s) filter (where p.is_served)             as baseline_delay_s,
        avg(p.delay_s - b.baseline_delay_s) filter (where p.is_served) as extra_delay_s,
        count(distinct p.trip_id)                                      as trips
    from passages p
    left join baseline b on b.line_ref = p.line_ref and b.hour_paris = p.hour_paris
    where p.active_disruption_id is not null
    group by p.active_disruption_id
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
    round(g.baseline_delay_s::numeric, 1)                              as baseline_delay_s,
    round(g.extra_delay_s::numeric, 1)                                 as extra_delay_s
from {{ ref('stg_disruptions') }} d
left join during g using (disruption_id)
