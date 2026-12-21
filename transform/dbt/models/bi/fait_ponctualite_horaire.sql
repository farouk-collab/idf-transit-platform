select
    p.line_ref                                         as code_ligne,
    p.service_date                                     as jour,
    p.hour_paris                                       as heure,
    p.is_rush                                          as heure_de_pointe,
    p.passages,
    p.skipped                                          as arrets_non_desservis,
    p.avg_delay_s                                      as retard_moyen_s,
    p.p90_delay_s                                      as retard_p90_s,
    p.on_time_rate                                     as taux_ponctualite,
    p.service_rate                                     as taux_service_assure,
    p.disruptions                                      as nb_perturbations
from {{ ref('fct_line_punctuality_hourly') }} p
