select
    zone,
    time                                     as hour_start,
    temperature_2m                           as temperature_c,
    coalesce(precipitation, 0)               as precipitation_mm,
    coalesce(snowfall, 0)                    as snowfall_cm,
    wind_speed_10m                           as wind_kmh,
    weather_code
from {{ source('raw', 'weather_hourly') }}
