select
    line_ref,
    route_id,
    short_name,
    long_name,
    mode,
    nullif(color, '')                         as color
from {{ source('ref', 'lines') }}
