-- Qualité de la détection par effet attendu, plus le taux de fausses alertes.
with detection as (
    select * from {{ ref('fct_disruption_detection') }}
),

by_effect as (
    select
        effect,
        count(*)                                                       as disruptions,
        count(*) filter (where is_detected)                            as detected,
        round(avg(case when is_detected then 1.0 else 0.0 end), 3)     as recall,
        percentile_cont(0.5) within group (order by detection_delay_min) as median_detection_delay_min
    from detection
    group by effect
),

false_alarms as (
    -- Fenêtres dégradées alors qu'aucune perturbation n'était en cours sur la ligne.
    -- (jointure latérale plutôt qu'un NOT EXISTS dans FILTER : ce dernier échoue en plan
    -- parallèle sous PostgreSQL, « subplan was not initialized »)
    select
        count(*) filter (where s.is_degraded)                          as degraded_windows,
        count(*) filter (where s.is_degraded and m.line_ref is null)   as unexplained_windows
    from {{ ref('stg_line_status') }} s
    left join lateral (
        select d.line_ref
        from {{ ref('stg_disruptions') }} d
        where d.line_ref = s.line_ref
          and s.window_end >= d.started_at
          and s.window_start <= d.ended_at + interval '10 minutes'
        limit 1
    ) m on true
)

select
    b.*,
    f.degraded_windows,
    f.unexplained_windows,
    round(f.unexplained_windows::numeric / nullif(f.degraded_windows, 0), 3) as false_alarm_share
from by_effect b
cross join false_alarms f
