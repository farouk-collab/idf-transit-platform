"""Consommateur : `transit.disruptions` → MongoDB (collection `disruptions`).

Une perturbation est un document vivant : elle s'ouvre, peut être mise à jour, puis se clôt.
On garde un document par perturbation (upsert sur `_id`) avec l'historique de ses états,
ce qui convient mieux à un stockage documentaire qu'à une table relationnelle.
"""
import json
import os
import signal
import time

from confluent_kafka import Consumer
from pymongo import MongoClient, UpdateOne

from kafka_utils import ensure_topics

TOPIC = os.getenv("DISRUPTIONS_TOPIC", "transit.disruptions")
BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "kafka:9092")
GROUP = os.getenv("CONSUMER_GROUP", "disruptions-mongo-sink")
MONGO_URI = os.getenv("MONGO_URI", "mongodb://transit:transit@mongodb:27017")
MONGO_DB = os.getenv("MONGO_DB", "transit")

_running = True


def _stop(*_):
    global _running
    _running = False


signal.signal(signal.SIGINT, _stop)
signal.signal(signal.SIGTERM, _stop)


def to_update(event: dict) -> UpdateOne:
    """Upsert idempotent : rejouer le même événement ne duplique pas l'historique."""
    state = {k: event[k] for k in ("status", "message", "severity", "event_time")}
    return UpdateOne(
        {"_id": event["disruption_id"]},
        {
            "$set": {
                **{k: event.get(k) for k in (
                    "line_ref", "line_name", "category", "cause", "planned", "effect", "severity", "service_ratio",
                    "message", "status", "stop_from", "stop_to", "announced_time", "start_time", "end_time", "source",
                )},
                "updated_at": event["event_time"],
            },
            "$addToSet": {"history": state},
        },
        upsert=True,
    )


def main() -> None:
    db = MongoClient(MONGO_URI)[MONGO_DB]
    db.disruptions.create_index([("line_ref", 1), ("status", 1)])
    db.disruptions.create_index([("category", 1), ("start_time", -1)])
    ensure_topics(BOOTSTRAP)
    consumer = Consumer({
        "bootstrap.servers": BOOTSTRAP, "group.id": GROUP,
        "auto.offset.reset": "earliest", "enable.auto.commit": False,
    })
    consumer.subscribe([TOPIC])
    total = 0
    print(f"[sink-mongo] écoute « {TOPIC} »", flush=True)
    try:
        while _running:
            msgs = consumer.consume(num_messages=200, timeout=1.0)
            events = [json.loads(m.value()) for m in msgs if not m.error()]
            if not events:
                continue
            # On réessaie le même lot tant que MongoDB refuse : les offsets ne sont validés
            # qu'après l'écriture, aucun événement n'est perdu.
            while _running:
                try:
                    db.disruptions.bulk_write([to_update(e) for e in events], ordered=True)
                    consumer.commit(asynchronous=False)
                    total += len(events)
                    print(f"[sink-mongo] {total} événements de perturbation (+{len(events)})", flush=True)
                    break
                except Exception as e:  # noqa: BLE001
                    print(f"[sink-mongo] erreur MongoDB ({e}) ; nouvel essai dans 2 s", flush=True)
                    time.sleep(2)
    finally:
        consumer.close()
        print("[sink-mongo] arrêt propre", flush=True)


if __name__ == "__main__":
    main()
