-- Aucune variable « état récent de la ligne » ne doit venir d'une fenêtre qui finit moins
-- d'une minute avant le passage (ou après) : ce serait une fuite du futur.
select event_id
from {{ ref('ml_delay_training') }}
where line_recent_window_end > scheduled_time - interval '1 minute'
