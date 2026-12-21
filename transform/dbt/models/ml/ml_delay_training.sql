-- Jeu d'entraînement du modèle de prédiction de retard (étape E5).
-- Cible : retard (s) d'une course à un arrêt.
-- Règle stricte : chaque variable doit être connue AVANT l'heure prévue du passage
-- (pas de fuite d'information du futur vers le passé).
with passages as (
    select
        *,
        row_number() over (partition by trip_id order by scheduled_time)            as stop_index,
        -- Retard au passage précédent de la même course : connu en temps réel.
        lag(delay_s) over (partition by trip_id order by scheduled_time)            as prev_stop_delay_s,
        lag(scheduled_time) over (partition by trip_id order by scheduled_time)     as prev_stop_time
    from {{ ref('int_passages_enriched') }}
)

select
    p.event_id,
    p.scheduled_time,
    p.service_date,
    -- cible
    p.delay_s                                                          as target_delay_s,
    -- contexte ligne / course
    p.line_ref,
    p.mode,
    p.direction,
    p.stop_index,
    p.prev_stop_delay_s,
    -- calendrier
    p.hour_paris,
    p.iso_dow,
    p.is_rush,
    -- perturbation en cours (annoncée ou déjà ouverte, donc connue)
    coalesce(p.active_category, 'aucune')                              as disruption_category,
    coalesce(p.active_effect, 'aucun')                                 as disruption_effect,
    coalesce(p.active_planned, false)                                  as disruption_planned,
    coalesce(p.minutes_since_disruption_start, -1)                     as minutes_since_disruption_start,
    -- météo
    coalesce(p.precipitation_mm, 0)                                    as precipitation_mm,
    coalesce(p.snowfall_cm, 0)                                         as snowfall_cm,
    p.temperature_c,
    p.wind_kmh,
    -- état récent de la ligne vu par Flink (fenêtre close au moins 1 min avant le passage)
    s.avg_delay_s                                                      as line_recent_avg_delay_s,
    s.late_share                                                       as line_recent_late_share,
    s.skipped                                                          as line_recent_skipped,
    coalesce(s.state, 'inconnu')                                       as line_recent_state,
    s.window_end                                                       as line_recent_window_end
from passages p
left join lateral (
    select st.*
    from {{ ref('stg_line_status') }} st
    where st.line_ref = p.line_ref
      and st.window_end <= p.scheduled_time - interval '1 minute'
      and st.window_end >= p.scheduled_time - interval '15 minutes'
    order by st.window_end desc
    limit 1
) s on true
where p.is_served
  and p.prev_stop_delay_s is not null
