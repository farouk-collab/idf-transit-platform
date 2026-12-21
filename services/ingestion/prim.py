"""Adaptateur IDFM PRIM (API SIRI Lite) → mêmes événements que le simulateur.

Deux appels, avec le jeton PRIM dans l'en-tête `apikey` :
- `estimated-timetable` : courses en cours et heures prévues/théoriques à chaque arrêt ;
- `general-message` : messages de perturbation par ligne.

Le format SIRI Lite (JSON) est imbriqué ; les fonctions `parse_*` sont pures et testées sur
des réponses d'exemple, le réseau n'est appelé que dans `PrimClient`.
"""
import hashlib
from datetime import datetime

import requests

BASE_URL = "https://prim.iledefrance-mobilites.fr/marketplace"


def _val(obj, default=None):
    """SIRI Lite enveloppe souvent les valeurs : {"value": "..."} ou [{"value": "..."}]."""
    if isinstance(obj, list):
        obj = obj[0] if obj else None
    if isinstance(obj, dict):
        return obj.get("value", default)
    return obj if obj is not None else default


def _ms(iso: str | None) -> int | None:
    if not iso:
        return None
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)


# Classement des messages PRIM (texte libre) dans les mêmes catégories que le simulateur.
# Ordre important : la première règle qui correspond l'emporte.
KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("accident_personne", ("accident de personne", "accident grave de personne")),
    ("greve", ("grève", "greve", "mouvement social")),
    ("travaux", ("travaux", "chantier", "maintenance programmée")),
    ("manifestation", ("manifestation", "préfecture", "prefecture", "rassemblement")),
    ("colis_suspect", ("bagage", "colis suspect", "objet abandonné")),
    ("intemperies", ("intempéries", "intemperies", "neige", "inondation", "chute d'arbre", "tempête", "verglas")),
    ("evenement", ("match", "concert", "événement", "evenement", "affluence")),
    ("signalisation", ("signalisation",)),
    ("panne_materiel", ("panne", "avarie", "train en difficulté")),
    ("malaise_voyageur", ("malaise", "voyageur malade")),
    ("incident_voyageur", ("incident voyageur", "voyageur sur les voies", "incident")),
]
PLANNED = {"travaux", "greve", "manifestation", "evenement"}
EFFECTS = {"travaux": "interrupted", "accident_personne": "interrupted", "colis_suspect": "interrupted",
           "manifestation": "stations_closed", "greve": "reduced_service"}


def classify(text: str) -> str:
    low = text.lower()
    for category, words in KEYWORDS:
        if any(w in low for w in words):
            return category
    return "information"


def _line_code(line_ref: str) -> str:
    # "STIF:Line::C01742:" → "C01742"
    parts = [p for p in line_ref.split(":") if p]
    return parts[-1] if parts else line_ref


def parse_estimated_timetable(payload: dict, now_ms: int, line_names: dict[str, str]) -> list[dict]:
    events = []
    deliveries = payload.get("Siri", {}).get("ServiceDelivery", {}).get("EstimatedTimetableDelivery", [])
    for delivery in deliveries:
        for frame in delivery.get("EstimatedJourneyVersionFrame", []):
            for journey in frame.get("EstimatedVehicleJourney", []):
                line = _line_code(_val(journey.get("LineRef"), ""))
                trip_id = _val(journey.get("DatedVehicleJourneyRef")) or _val(
                    journey.get("FramedVehicleJourneyRef", {}).get("DatedVehicleJourneyRef"), "")
                destination = _val(journey.get("DestinationName"), "")
                direction = 1 if str(_val(journey.get("DirectionRef"), "")).lower() in ("r", "retour", "1") else 0
                for call in journey.get("EstimatedCalls", {}).get("EstimatedCall", []):
                    stop_id = _val(call.get("StopPointRef"), "")
                    aimed = _ms(call.get("AimedDepartureTime") or call.get("AimedArrivalTime"))
                    expected = _ms(call.get("ExpectedDepartureTime") or call.get("ExpectedArrivalTime"))
                    if aimed is None or expected is None:
                        continue
                    cancelled = str(call.get("DepartureStatus") or call.get("ArrivalStatus") or "").lower()
                    events.append({
                        "type": "passage",
                        "event_id": f"{trip_id}:{stop_id}",
                        "status": "skipped" if cancelled in ("cancelled", "missed") else "served",
                        "disruption_id": None,
                        "line_ref": line,
                        "line_name": line_names.get(line, line),
                        "mode": None,
                        "trip_id": trip_id,
                        "direction": direction,
                        "destination": destination,
                        "stop_id": stop_id,
                        "stop_name": _val(call.get("StopPointName"), stop_id),
                        "lat": None,
                        "lon": None,
                        "scheduled_time": aimed,
                        "expected_time": expected,
                        "delay_s": round((expected - aimed) / 1000),
                        "event_time": now_ms,
                        "source": "prim",
                    })
    return events


def parse_general_message(payload: dict, now_ms: int) -> list[dict]:
    events = []
    deliveries = payload.get("Siri", {}).get("ServiceDelivery", {}).get("GeneralMessageDelivery", [])
    for delivery in deliveries:
        for msg in delivery.get("InfoMessage", []):
            content = msg.get("Content", {})
            lines = content.get("LineRef", []) or [{"value": ""}]
            texts = content.get("Message", [])
            text = _val(texts[0].get("MessageText")) if texts else ""
            ident = msg.get("InfoMessageIdentifier") or hashlib.sha1(text.encode()).hexdigest()[:12]
            for line in lines:
                code = _line_code(_val(line, ""))
                category = classify(text)
                start = _ms(msg.get("RecordedAtTime")) or now_ms
                events.append({
                    "type": "disruption",
                    "disruption_id": f"PRIM-{_val(ident)}-{code}",
                    "status": "open" if start <= now_ms else "announced",
                    "line_ref": code,
                    "line_name": code,
                    "category": category,
                    "cause": _val(msg.get("InfoChannelRef"), "information"),
                    "planned": category in PLANNED,
                    "effect": EFFECTS.get(category, "delay"),
                    "severity": "major" if "Perturbation" in str(_val(msg.get("InfoChannelRef"), "")) else "minor",
                    "service_ratio": None,
                    "message": text,
                    "stop_from": None,
                    "stop_to": None,
                    "announced_time": now_ms,
                    "start_time": start,
                    "end_time": _ms(msg.get("ValidUntilTime")),
                    "event_time": now_ms,
                    "source": "prim",
                })
    return events


class PrimClient:
    def __init__(self, api_key: str, timeout: float = 15.0):
        self.session = requests.Session()
        self.session.headers.update({"apikey": api_key, "Accept": "application/json"})
        self.timeout = timeout

    def estimated_timetable(self, line_code: str) -> dict:
        r = self.session.get(f"{BASE_URL}/estimated-timetable",
                             params={"LineRef": f"STIF:Line::{line_code}:"}, timeout=self.timeout)
        r.raise_for_status()
        return r.json()

    def general_message(self, line_code: str) -> dict:
        r = self.session.get(f"{BASE_URL}/general-message",
                             params={"LineRef": f"STIF:Line::{line_code}:"}, timeout=self.timeout)
        r.raise_for_status()
        return r.json()
