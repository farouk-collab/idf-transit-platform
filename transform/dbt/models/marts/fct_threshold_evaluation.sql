-- Évaluation honnête des seuils par ligne et par heure contre les règles fixes d'origine.
-- Les seuils sont appris sur la partie la plus ancienne de l'historique (60 %) et testés
-- sur la plus récente (40 %), jamais vue à l'apprentissage. Les deux règles sont appliquées
-- aux mêmes fenêtres de test.
with status as (
    select * from {{ ref('stg_line_status') }}
),

disruptions as (
    select * from {{ ref('stg_disruptions') }}
    where source = 'simulator'
),

bounds as (
    select
        min(window_end)                                                                  as first_window,
        max(window_end)                                                                  as last_window,
        min(window_end) + (max(window_end) - min(window_end)) * {{ var('evaluation_train_share') }} as cutoff
    from status
),

train as (
    select s.* from status s cross join bounds b where s.window_end < b.cutoff
),

calm as (
    {{ calm_windows('train', 'disruptions') }}
),

lines as (
    select distinct line_ref from status
),

{{ threshold_ctes('calm', 'lines', 'learned') }},

test as (
    select
        s.*,
        {{ line_state(120, 300, 0.5) }}                                                  as state_fixed,
        {{ line_state('coalesce(t.slow_delay_s, 120)', 'coalesce(t.disrupted_delay_s, 300)', 'coalesce(t.late_share_max, 0.5)') }} as state_learned
    from status s
    cross join bounds b
    left join learned t on t.line_ref = s.line_ref and t.hour_paris = s.hour_paris
    where s.window_end >= b.cutoff
),

test_flags as (
    select
        t.*,
        m.hit is not null                                                                as is_explained
    from test t
    left join lateral (
        select 1 as hit
        from disruptions d
        where d.line_ref = t.line_ref
          and t.window_end >= d.started_at
          and t.window_start <= d.ended_at + interval '10 minutes'
        limit 1
    ) m on true
),

rules as (
    select 'fixes' as rule, line_ref, window_end, state_fixed as state, is_explained from test_flags
    union all
    select 'par_ligne_heure', line_ref, window_end, state_learned, is_explained from test_flags
),

false_alarms as (
    select
        rule,
        count(*) filter (where state <> 'normal')                                        as degraded_windows,
        count(*) filter (where state <> 'normal' and not is_explained)                   as unexplained_windows
    from rules
    group by rule
),

test_disruptions as (
    select d.*
    from disruptions d
    cross join bounds b
    where d.started_at >= b.cutoff
      and d.ended_at <= b.last_window
),

detection as (
    select
        r.rule,
        d.disruption_id,
        d.effect,
        min(r.window_end) filter (where r.state <> 'normal')                             as detected_at,
        d.started_at
    from test_disruptions d
    join rules r
      on r.line_ref = d.line_ref
     and r.window_end >= d.started_at
     and r.window_end <= d.ended_at + interval '10 minutes'
    group by r.rule, d.disruption_id, d.effect, d.started_at
),

by_effect as (
    select
        rule,
        effect,
        count(*)                                                                         as disruptions,
        count(detected_at)                                                               as detected,
        round(count(detected_at)::numeric / count(*), 3)                                 as recall,
        round((percentile_cont(0.5) within group (
            order by extract(epoch from detected_at - started_at) / 60.0))::numeric, 1)  as median_delay_min
    from detection
    group by rule, effect
)

select
    e.rule,
    e.effect,
    e.disruptions,
    e.detected,
    e.recall,
    e.median_delay_min,
    f.degraded_windows,
    f.unexplained_windows,
    round(f.unexplained_windows::numeric / nullif(f.degraded_windows, 0), 3)            as false_alarm_share
from by_effect e
join false_alarms f using (rule)
