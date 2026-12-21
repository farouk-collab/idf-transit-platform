-- Seuils de détection par ligne et par heure, lus en direct par le job Flink (jointure de
-- recherche JDBC, cache d'une heure). Recalculés à chaque passage de dbt sur tout l'historique.
{{ config(
    post_hook=["create unique index if not exists line_hour_thresholds_pk on {{ this }} (line_ref, hour_paris)"]
) }}

with status as (
    select * from {{ ref('stg_line_status') }}
),

disruptions as (
    select * from {{ ref('stg_disruptions') }}
),

calm as (
    {{ calm_windows('status', 'disruptions') }}
),

lines as (
    select distinct line_ref from status
    union
    select distinct line_ref from {{ ref('stg_lines') }}
),

{{ threshold_ctes('calm', 'lines', 'thresholds') }}

select * from thresholds
