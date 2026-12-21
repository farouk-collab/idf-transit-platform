-- Dernier état connu de chaque ligne (Flink) : tuile « temps réel » des tableaux de bord.
select distinct on (s.line_ref)
    s.line_ref                                         as code_ligne,
    s.state                                            as etat,
    s.reason                                           as raison,
    s.avg_delay_s                                      as retard_moyen_s,
    s.skipped                                          as arrets_non_desservis,
    s.window_end                                       as calcule_a
from {{ ref('stg_line_status') }} s
order by s.line_ref, s.window_end desc
