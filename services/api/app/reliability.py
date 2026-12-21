"""Fiabilité d'un itinéraire : historique de la ligne à cette heure (dbt) + état en direct (Flink).

Fiabilité d'un tronçon = part des passages assurés × part de ceux-ci à l'heure (moins de 3 min de
retard), mesurées sur la même ligne et la même heure les jours précédents. Celle d'un trajet est
le produit de ses tronçons (il faut que chacun se passe bien). L'état en direct n'est pas mélangé
à l'historique : il est affiché à part et ne sert qu'au classement « le plus fiable maintenant ».
"""

LIVE_PENALTY = {"normal": 1.0, "ralenti": 0.9, "perturbe": 0.7, "interrompu": 0.3}
MIN_PASSAGES = 30  # en dessous, l'historique n'est pas assez solide pour afficher un pourcentage


def leg_reliability(row: dict | None) -> dict:
    row = row or {}
    passages = int(row.get("passages") or 0)
    on_time = row.get("on_time_rate")
    service = row.get("service_rate")
    score = None
    if passages >= MIN_PASSAGES and on_time is not None and service is not None:
        score = round(float(on_time) * float(service), 3)
    return {
        "score": score,
        "on_time_rate": None if on_time is None else round(float(on_time), 3),
        "service_rate": None if service is None else round(float(service), 3),
        "avg_delay_s": None if row.get("avg_delay_s") is None else round(float(row["avg_delay_s"])),
        "samples": passages,
        "live_state": row.get("state") or None,
        "live_reason": row.get("reason") or None,
        "open_disruptions": int(row.get("open_disruptions") or 0),
        "disruption_categories": [c for c in (row.get("categories") or "").split(",") if c],
    }


def option_reliability(legs: list[dict]) -> dict:
    """Agrège les tronçons d'une option (les tronçons sans historique, comme les bus, sont ignorés)."""
    scores = [leg["reliability"]["score"] for leg in legs if leg.get("reliability", {}).get("score") is not None]
    score = None
    if scores:
        score = 1.0
        for s in scores:
            score *= s
        score = round(score, 3)
    delay = sum(leg["reliability"]["avg_delay_s"] or 0 for leg in legs if leg.get("reliability"))
    penalty = 1.0
    for leg in legs:
        penalty *= LIVE_PENALTY.get(leg.get("reliability", {}).get("live_state") or "normal", 1.0)
    disrupted = any((leg.get("reliability", {}).get("live_state") or "normal") != "normal"
                    or leg.get("reliability", {}).get("open_disruptions") for leg in legs)
    return {
        "score": score,
        "covered_legs": len(scores),
        "expected_delay_s": round(delay),
        "live_score": None if score is None else round(score * penalty, 3),
        "disrupted_now": disrupted,
    }
