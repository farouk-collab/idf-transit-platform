select
    d.disruption_id                                    as id_perturbation,
    d.line_ref                                         as code_ligne,
    {{ category_label('d.category') }}                 as type_perturbation,
    case when d.planned then 'Prévue' else 'Imprévue' end as nature,
    {{ effect_label('d.effect') }}                     as effet,
    d.severity                                         as gravite,
    d.started_at                                       as debut,
    d.ended_at                                         as fin,
    (d.started_at at time zone 'Europe/Paris')::date   as jour,
    d.is_closed                                        as terminee,
    d.duration_min                                     as duree_min,
    d.announce_lead_min                                as annonce_avant_min,
    d.passages_during                                  as passages_concernes,
    d.skipped_stops                                    as arrets_non_desservis,
    d.extra_delay_s                                    as retard_supplementaire_s,
    det.is_detected                                    as detectee_par_flink,
    det.detection_delay_min                            as delai_detection_min
from {{ ref('fct_disruption_impact') }} d
left join {{ ref('fct_disruption_detection') }} det using (disruption_id)
