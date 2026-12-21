"""Météo horaire (Open-Meteo, sans clé) : variable explicative des retards pour le modèle ML."""
import pandas as pd
import requests

URL = "https://api.open-meteo.com/v1/forecast"
# Quelques points répartis sur la région : la pluie n'est pas uniforme sur l'Île-de-France.
POINTS = {
    "paris_centre": (48.8566, 2.3522),
    "la_defense": (48.8919, 2.2380),
    "orly": (48.7286, 2.3594),
    "roissy": (49.0040, 2.5710),
    "marne_la_vallee": (48.8706, 2.7826),
}
VARIABLES = ["temperature_2m", "precipitation", "snowfall", "wind_speed_10m", "weather_code"]


def to_frame(zone: str, payload: dict) -> pd.DataFrame:
    hourly = payload["hourly"]
    df = pd.DataFrame({"time": pd.to_datetime(hourly["time"], utc=True)})
    for var in VARIABLES:
        df[var] = hourly.get(var)
    df.insert(0, "zone", zone)
    return df


def fetch(past_days: int = 7, forecast_days: int = 2, session: requests.Session | None = None) -> pd.DataFrame:
    s = session or requests.Session()
    frames = []
    for zone, (lat, lon) in POINTS.items():
        r = s.get(URL, params={"latitude": lat, "longitude": lon, "hourly": ",".join(VARIABLES),
                               "past_days": past_days, "forecast_days": forecast_days, "timezone": "UTC"},
                  timeout=30)
        r.raise_for_status()
        frames.append(to_frame(zone, r.json()))
    return pd.concat(frames, ignore_index=True)
