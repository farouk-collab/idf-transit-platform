-- Une ligne par perturbation : son dernier état connu et ses dates effectives.
with events as (
    select * from {{ source('raw', 'disruption_events') }}
),

latest as (
    select distinct on (disruption_id) *
    from events
    order by disruption_id, event_time desc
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
    m.closed_at is not null                                      as is_closed,
    extract(epoch from coalesce(m.closed_at, l.end_time) - coalesce(m.opened_at, l.start_time)) / 60.0
                                                                 as duration_min,
    case when m.announced_at is not null
         then extract(epoch from coalesce(m.opened_at, l.start_time) - m.announced_at) / 60.0 end
                                                                 as announce_lead_min
from latest l
join milestones m using (disruption_id)
