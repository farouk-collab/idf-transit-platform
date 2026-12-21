"""Itinéraires à pied, à vélo et en voiture (routeur OSRM d'OpenStreetMap, avec estimation de repli).

Le routeur public routing.openstreetmap.de calcule de vrais tracés sur le réseau routier OSM.
Il ne connaît pas le trafic : pour la voiture on ajoute une marge selon l'heure (pointe parisienne)
et un temps de stationnement, et on le dit. S'il ne répond pas, on estime à partir de la distance
à vol d'oiseau (facteur de détour 1,3) et d'une vitesse moyenne par mode.
"""
import math

import httpx

OSRM = {"foot": "https://routing.openstreetmap.de/routed-foot/route/v1/foot",
        "bike": "https://routing.openstreetmap.de/routed-bike/route/v1/bike",
        "car": "https://routing.openstreetmap.de/routed-car/route/v1/driving"}
SPEED_KMH = {"foot": 4.8, "bike": 15.0, "car": 22.0}
DETOUR = 1.3
PARKING_MIN = 5
LABEL = {"foot": "À pied", "bike": "À vélo", "car": "En voiture"}
CO2_G_PER_KM = {"foot": 0, "bike": 0, "car": 193}  # voiture thermique moyenne (ADEME, ordre de grandeur)


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def traffic_factor(hour: int) -> float:
    """Marge de circulation en Île-de-France : forte aux heures de pointe, faible la nuit."""
    if hour in (7, 8, 9, 17, 18, 19):
        return 1.6
    if 22 <= hour or hour < 6:
        return 1.05
    return 1.25


def summarize(mode: str, distance_km: float, duration_min: float, geometry: list, source: str, hour: int) -> dict:
    note = None
    if mode == "car":
        duration_min = duration_min * traffic_factor(hour) + PARKING_MIN
        note = "Estimation : routeur sans trafic réel, marge selon l'heure + 5 min de stationnement."
    if source == "estimation":
        note = "Estimation à vol d'oiseau (routeur indisponible)." + (f" {note}" if note else "")
    return {
        "mode": mode, "label": LABEL[mode], "duration_min": max(1, round(duration_min)),
        "distance_km": round(distance_km, 1), "co2_g": round(distance_km * CO2_G_PER_KM[mode]),
        "geometry": geometry, "source": source, "note": note,
    }


async def route(client: httpx.AsyncClient, mode: str, a: tuple[float, float], b: tuple[float, float], hour: int) -> dict:
    url = f"{OSRM[mode]}/{a[1]},{a[0]};{b[1]},{b[0]}"
    try:
        res = await client.get(url, params={"overview": "simplified", "geometries": "geojson"}, timeout=8)
        res.raise_for_status()
        r = res.json()["routes"][0]
        geometry = [[lat, lon] for lon, lat in r["geometry"]["coordinates"]]
        return summarize(mode, r["distance"] / 1000, r["duration"] / 60, geometry, "osrm", hour)
    except Exception:  # noqa: BLE001 — routeur public indisponible : estimation honnête
        km = haversine_km(a, b) * DETOUR
        return summarize(mode, km, km / SPEED_KMH[mode] * 60, [list(a), list(b)], "estimation", hour)
