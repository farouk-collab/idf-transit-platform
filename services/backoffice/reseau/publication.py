"""Publication d'une annonce vers le réseau, via l'API (sans dépendance à Django : testé seul)."""
from datetime import datetime

import requests

PLANNED = {"travaux", "greve", "manifestation", "evenement"}


def build_payload(line_ref: str, category: str, effect: str, message: str, start: datetime, end: datetime,
                  now: datetime) -> dict:
    """Convertit une annonce (dates absolues) au format de POST /disruptions (délais en minutes)."""
    if end <= start:
        raise ValueError("la fin doit être après le début")
    starts_in = max(0, int((start - now).total_seconds() // 60))
    duration = max(5, int((end - max(start, now)).total_seconds() // 60))
    return {"line_ref": line_ref, "category": category, "effect": effect, "message": message,
            "planned": category in PLANNED or starts_in > 0, "starts_in_min": starts_in, "duration_min": duration}


def publish(api_url: str, user: str, password: str, payload: dict, session: requests.Session | None = None) -> str:
    s = session or requests.Session()
    tok = s.post(f"{api_url}/auth/token", data={"username": user, "password": password}, timeout=10)
    tok.raise_for_status()
    r = s.post(f"{api_url}/disruptions", json=payload, timeout=10,
               headers={"Authorization": f"Bearer {tok.json()['access_token']}"})
    r.raise_for_status()
    return r.json()["disruption_id"]
