-- Une perturbation ne peut pas finir avant d'avoir commencé, ni s'ouvrir avant d'être annoncée.
select disruption_id
from {{ ref('stg_disruptions') }}
where ended_at < started_at
   or (announced_at is not null and started_at < announced_at)
