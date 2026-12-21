-- Matérialisé en table (petite) et indexé : il est joint à chaque passage dans l'intermédiaire.
{{ config(materialized='table', indexes=[{'columns': ['line_ref', 'started_at']}, {'columns': ['disruption_id'], 'unique': True}]) }}

-- Une ligne par perturbation : son dernier état connu et ses dates effectives.
with events as (
    select * from {{ source('raw', 'disruption_events') }}
),

latest as (
    select distinct on (disruption_id) *
    from events
    order by disruption_id, event_time desc
),

clock as (
    -- Horloge des données (le simulateur peut être en avance sur l'heure réelle).
    select max(event_time) as now_data from {{ source('raw', 'passages') }}
),

milestones as (
    select
        disruption_id,
        min(event_time) filter (where status = 'announced') as announced_at,
        min(event_time) filter (where status = 'open')      as opened_at,
        min(event_time) filter (where status = 'closed')    as closed_at
    from events
    group by disruption_id
)

select
    l.disruption_id,
    l.source,
    l.line_ref,
    l.category,
    l.planned,
    l.effect,
    l.severity,
    l.service_ratio,
    l.stop_from,
    l.stop_to,
    l.message,
    l.status                                                     as last_status,
    m.announced_at,
    coalesce(m.opened_at, l.start_time)                          as started_at,
    coalesce(m.closed_at, l.end_time)                            as ended_at,
    -- Close si l'événement « closed » a été reçu, ou si sa fin prévue est dépassée sans nouvelles
    -- (source arrêtée entre-temps) : une perturbation ne reste pas « en cours » indéfiniment.
    m.closed_at is not null or coalesce(l.end_time, 'infinity') < c.now_data
                                                                 as is_closed,
    extract(epoch from coalesce(m.closed_at, l.end_time) - coalesce(m.opened_at, l.start_time)) / 60.0
                                                                 as duration_min,
    case when m.announced_at is not null
         then extract(epoch from coalesce(m.opened_at, l.start_time) - m.announced_at) / 60.0 end
                                                                 as announce_lead_min
from latest l
join milestones m using (disruption_id)
cross join clock c
