-- Chaque passage relié au contexte qui l'explique :
--   * la perturbation active sur sa ligne à l'heure prévue (la plus grave si plusieurs) ;
--   * la météo de l'heure.
-- C'est la base commune des marts et du jeu d'entraînement ML : matérialisée en table pour que
-- chaque mart ne refasse pas la jointure (≈ 1 million de passages).
{{ config(materialized='table', indexes=[{'columns': ['line_ref', 'scheduled_time']}, {'columns': ['trip_id', 'scheduled_time']}]) }}
with passages as (
    select * from {{ ref('stg_passages') }}
),

disruptions as (
    select * from {{ ref('stg_disruptions') }}
),

weather as (
    select * from {{ ref('stg_weather') }} where zone = '{{ var("weather_zone") }}'
)

select
    p.*,
    d.disruption_id                                   as active_disruption_id,
    d.category                                        as active_category,
    d.effect                                          as active_effect,
    d.planned                                         as active_planned,
    extract(epoch from p.scheduled_time - d.started_at) / 60.0 as minutes_since_disruption_start,
    w.precipitation_mm,
    w.snowfall_cm,
    w.temperature_c,
    w.wind_kmh
from passages p
left join lateral (
    select d.*
    from disruptions d
    where d.line_ref = p.line_ref
      and p.scheduled_time >= d.started_at
      and p.scheduled_time < d.ended_at
    order by case d.effect
                 when 'interrupted' then 1
                 when 'stations_closed' then 2
                 when 'reduced_service' then 3
                 else 4
             end,
             d.started_at desc
    limit 1
) d on true
left join weather w
    on w.hour_start = date_trunc('hour', p.scheduled_time)
