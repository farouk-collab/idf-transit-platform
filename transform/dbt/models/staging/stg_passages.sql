-- Passages enrichis des attributs temporels en heure de Paris.
select
    event_id,
    source,
    status,
    status = 'served'                                         as is_served,
    disruption_id,
    line_ref,
    line_name,
    mode,
    trip_id,
    direction,
    stop_id,
    stop_name,
    scheduled_time,
    expected_time,
    delay_s,
    (scheduled_time at time zone '{{ var("tz") }}')::date      as service_date,
    extract(hour from scheduled_time at time zone '{{ var("tz") }}')::int as hour_paris,
    extract(isodow from scheduled_time at time zone '{{ var("tz") }}')::int as iso_dow,
    extract(hour from scheduled_time at time zone '{{ var("tz") }}')::int between 7 and 9
        or extract(hour from scheduled_time at time zone '{{ var("tz") }}')::int between 17 and 19 as is_rush,
    status = 'served' and delay_s > {{ var("late_threshold_s") }} as is_late
from {{ source('raw', 'passages') }}
