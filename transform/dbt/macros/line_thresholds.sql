{#
  Seuils de détection par ligne et par heure, appris sur les fenêtres « calmes » (aucune perturbation
  en cours sur la ligne, aucun arrêt supprimé). Pour chaque (ligne, heure de Paris) :
    slow_delay_s      : retard moyen au-delà duquel la ligne est « ralentie »
                        = max(120 s, quantile haut du retard normal + marge)
    disrupted_delay_s : retard moyen au-delà duquel elle est « perturbée »
                        = max(300 s, quantile haut + 3 min)
    late_share_max    : part de trains à +3 min au-delà de laquelle elle est « perturbée »
  Repli quand l'historique est trop court : seuils de l'heure toutes lignes confondues, puis
  règles fixes d'origine (120 s / 300 s / 50 %).
#}

{% macro calm_windows(status_cte, disruptions_cte) %}
    select s.*
    from {{ status_cte }} s
    left join lateral (
        select 1 as hit
        from {{ disruptions_cte }} d
        where d.line_ref = s.line_ref
          and s.window_end >= d.started_at
          and s.window_start <= d.ended_at + interval '10 minutes'
        limit 1
    ) m on true
    where m.hit is null
      and s.skipped = 0
{% endmacro %}

{% macro threshold_ctes(calm_cte, lines_cte, name) %}
    {%- set q = var('threshold_quantile') -%}
    {%- set margin = var('threshold_margin_s') -%}
    {%- set min_n = var('threshold_min_windows') -%}
{{ name }}_by_line_hour as (
    select
        line_ref,
        hour_paris,
        count(*)                                                              as n,
        percentile_cont({{ q }}) within group (order by avg_delay_s)          as q_delay,
        percentile_cont({{ q }}) within group (order by late_share)           as q_late
    from {{ calm_cte }}
    group by 1, 2
),

{{ name }}_by_hour as (
    select
        hour_paris,
        count(*)                                                              as n,
        percentile_cont({{ q }}) within group (order by avg_delay_s)          as q_delay,
        percentile_cont({{ q }}) within group (order by late_share)           as q_late
    from {{ calm_cte }}
    group by 1
),

{{ name }}_chosen as (
    select
        l.line_ref,
        h.hour_paris,
        case
            when lh.n >= {{ min_n }} then 'ligne_heure'
            when bh.n >= {{ min_n }} then 'heure'
            else 'defaut'
        end                                                                   as source,
        coalesce(lh.n, 0)                                                     as calm_windows,
        case when lh.n >= {{ min_n }} then lh.q_delay when bh.n >= {{ min_n }} then bh.q_delay end as q_delay,
        case when lh.n >= {{ min_n }} then lh.q_late  when bh.n >= {{ min_n }} then bh.q_late  end as q_late
    from {{ lines_cte }} l
    cross join generate_series(0, 23) as h(hour_paris)
    left join {{ name }}_by_line_hour lh on lh.line_ref = l.line_ref and lh.hour_paris = h.hour_paris
    left join {{ name }}_by_hour bh on bh.hour_paris = h.hour_paris
),

{{ name }} as (
    select
        line_ref,
        hour_paris,
        source,
        calm_windows,
        greatest(120, round(coalesce(q_delay, 0) + {{ margin }}))::int                    as slow_delay_s,
        greatest(300, round(coalesce(q_delay, 0) + 180))::int                             as disrupted_delay_s,
        least(0.9, greatest(0.5, round((coalesce(q_late, 0) + 0.15)::numeric, 3)))::double precision as late_share_max
    from {{ name }}_chosen
)
{% endmacro %}

{# État d'une fenêtre selon des seuils donnés (mêmes règles que le job Flink). #}
{% macro line_state(slow, disrupted, late_max) %}
    case
        when skipped > 0.3 * passages then 'interrompu'
        when skipped > 0 or avg_delay_s > {{ disrupted }} or late_share > {{ late_max }} then 'perturbe'
        when avg_delay_s > {{ slow }} then 'ralenti'
        else 'normal'
    end
{% endmacro %}
