select
    {{ category_label('category') }}                   as type_perturbation,
    case when planned then 'Prévue' else 'Imprévue' end as nature,
    {{ effect_label('effect') }}                       as effet,
    disruptions                                        as nombre,
    avg_duration_min                                   as duree_moyenne_min,
    avg_announce_lead_min                              as annonce_moyenne_avant_min,
    skipped_stops                                      as arrets_non_desservis,
    avg_extra_delay_s                                  as retard_supplementaire_moyen_s
from {{ ref('fct_category_impact') }}
