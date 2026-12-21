-- Dimension ligne (une ligne par ligne du réseau structurant).
select
    line_ref                                           as code_ligne,
    {{ line_label('mode', 'short_name') }}             as ligne,
    case mode when 'metro' then 'Métro' when 'rail' then 'RER / Train' else 'Tramway' end as mode,
    '#' || coalesce(color, '666666')                   as couleur
from {{ ref('stg_lines') }}
where short_name <> 'TER'
