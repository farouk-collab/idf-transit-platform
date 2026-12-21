-- Le job Flink repère-t-il les perturbations, et en combien de temps ?
-- Une perturbation est « détectée » si une fenêtre Flink de sa ligne passe à un état dégradé
-- entre son début et sa fin (+ 10 min de marge pour la fenêtre glissante).
with disruptions as (
    select * from {{ ref('stg_disruptions') }}
    where source = 'simulator'
),

status as (
    select * from {{ ref('stg_line_status') }}
),

coverage as (
    -- On n'évalue que les perturbations sur une période réellement couverte par Flink.
    select min(window_end) as first_window, max(window_end) as last_window from status
),

first_detection as (
    select
        d.disruption_id,
        min(s.window_end) filter (where s.is_degraded)                 as detected_at
    from disruptions d
    join status s
      on s.line_ref = d.line_ref
     and s.window_end >= d.started_at
     and s.window_end <= d.ended_at + interval '10 minutes'
    group by d.disruption_id
)

select
    d.disruption_id,
    d.line_ref,
    d.category,
    d.effect,
    d.severity,
    d.started_at,
    d.ended_at,
    f.detected_at,
    f.detected_at is not null                                          as is_detected,
    round((extract(epoch from f.detected_at - d.started_at) / 60.0)::numeric, 1) as detection_delay_min
from disruptions d
cross join coverage c
left join first_detection f using (disruption_id)
where d.started_at >= c.first_window
  and d.ended_at <= c.last_window
