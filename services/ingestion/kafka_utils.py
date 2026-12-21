"""Création idempotente des topics au démarrage.

Sans cela, un consommateur abonné à un topic pas encore créé ne le découvre qu'au prochain
rafraîchissement des métadonnées (5 min par défaut) et rate le début du flux.
"""
import time

from confluent_kafka.admin import AdminClient, NewTopic

TOPICS = {"transit.passages": 4, "transit.disruptions": 1, "transit.line_status": 4, "transit.stop_alerts": 1}


def ensure_topics(bootstrap: str, topics: dict[str, int] = TOPICS, retries: int = 30) -> None:
    admin = AdminClient({"bootstrap.servers": bootstrap})
    for attempt in range(retries):
        try:
            existing = set(admin.list_topics(timeout=5).topics)
            missing = [NewTopic(name, num_partitions=n, replication_factor=1)
                       for name, n in topics.items() if name not in existing]
            for fut in admin.create_topics(missing).values() if missing else []:
                try:
                    fut.result()
                except Exception as e:  # noqa: BLE001 — déjà créé par un autre service
                    if "TOPIC_ALREADY_EXISTS" not in str(e):
                        raise
            return
        except Exception as e:  # noqa: BLE001
            print(f"[kafka] topics pas encore prêts ({e}) ; essai {attempt + 1}/{retries}", flush=True)
            time.sleep(2)
    raise RuntimeError("impossible de créer les topics Kafka")
