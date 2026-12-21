"""Consommateur : `transit.passages` + `transit.disruptions` → TimescaleDB.

- passages      → raw.passages (hypertable) ;
- perturbations → raw.disruption_events (journal relationnel, une ligne par changement d'état).


Insertion par lots avec dédoublonnage (ON CONFLICT DO NOTHING sur event_id + scheduled_time).
Les offsets Kafka ne sont validés qu'après un commit PostgreSQL réussi : « au moins une fois »
côté Kafka + idempotence côté base = chaque passage n'est stocké qu'une fois, même après un
redémarrage.
"""
import json
import os
import signal
import time

import psycopg2
from confluent_kafka import Consumer
from psycopg2.extras import execute_values

from kafka_utils import ensure_topics

TOPIC = os.getenv("PASSAGES_TOPIC", "transit.passages")
DIS_TOPIC = os.getenv("DISRUPTIONS_TOPIC", "transit.disruptions")
BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "kafka:9092")
GROUP = os.getenv("CONSUMER_GROUP", "passages-timescale-sink")
DSN = os.getenv("PG_DSN", "postgresql://transit:transit@timescaledb:5432/transit")
BATCH = int(os.getenv("BATCH_SIZE", "500"))
FLUSH_SEC = float(os.getenv("FLUSH_SECONDS", "2"))

_running = True


def _stop(*_):
    global _running
    _running = False


signal.signal(signal.SIGINT, _stop)
signal.signal(signal.SIGTERM, _stop)

INSERT = (
    "INSERT INTO raw.passages (event_id, source, status, disruption_id, line_ref, line_name, mode, trip_id, direction, destination, "
    "stop_id, stop_name, lat, lon, scheduled_time, expected_time, delay_s, event_time) VALUES %s "
    "ON CONFLICT DO NOTHING"
)
TEMPLATE = (
    "(%(event_id)s, %(source)s, %(status)s, %(disruption_id)s, %(line_ref)s, %(line_name)s, %(mode)s, %(trip_id)s, %(direction)s, "
    "%(destination)s, %(stop_id)s, %(stop_name)s, %(lat)s, %(lon)s, to_timestamp(%(scheduled_time)s/1000.0), "
    "to_timestamp(%(expected_time)s/1000.0), %(delay_s)s, to_timestamp(%(event_time)s/1000.0))"
)

DIS_INSERT = (
    "INSERT INTO raw.disruption_events (disruption_id, status, source, line_ref, category, planned, effect, severity, "
    "service_ratio, stop_from, stop_to, message, announced_time, start_time, end_time, event_time) VALUES %s "
    "ON CONFLICT DO NOTHING"
)
DIS_TEMPLATE = (
    "(%(disruption_id)s, %(status)s, %(source)s, %(line_ref)s, %(category)s, %(planned)s, %(effect)s, %(severity)s, "
    "%(service_ratio)s, %(stop_from)s, %(stop_to)s, %(message)s, to_timestamp(%(announced_time)s/1000.0), "
    "to_timestamp(%(start_time)s/1000.0), to_timestamp(%(end_time)s/1000.0), to_timestamp(%(event_time)s/1000.0))"
)


def connect_pg():
    while _running:
        try:
            conn = psycopg2.connect(DSN)
            conn.autocommit = False
            return conn
        except Exception as e:  # noqa: BLE001
            print(f"[sink-ts] PostgreSQL indisponible ({e}) ; nouvel essai dans 2 s", flush=True)
            time.sleep(2)
    return None


def main() -> None:
    ensure_topics(BOOTSTRAP)
    consumer = Consumer({
        "bootstrap.servers": BOOTSTRAP, "group.id": GROUP,
        "auto.offset.reset": "earliest", "enable.auto.commit": False,
    })
    consumer.subscribe([TOPIC, DIS_TOPIC])
    pg = connect_pg()
    buf, last, total = [], time.time(), 0
    print(f"[sink-ts] écoute « {TOPIC} » et « {DIS_TOPIC} »", flush=True)
    try:
        while _running:
            msg = consumer.poll(1.0)
            if msg is not None and not msg.error():
                buf.append(json.loads(msg.value()))
            if buf and (len(buf) >= BATCH or time.time() - last >= FLUSH_SEC):
                try:
                    passages = [e for e in buf if e["type"] == "passage"]
                    disruptions = [e for e in buf if e["type"] == "disruption"]
                    with pg.cursor() as cur:
                        if passages:
                            execute_values(cur, INSERT, passages, template=TEMPLATE)
                        if disruptions:
                            execute_values(cur, DIS_INSERT, disruptions, template=DIS_TEMPLATE)
                    pg.commit()
                    consumer.commit(asynchronous=False)
                    total += len(buf)
                    print(f"[sink-ts] {total} événements en base (+{len(passages)} passages, "
                          f"+{len(disruptions)} perturbations)", flush=True)
                    buf, last = [], time.time()
                except Exception as e:  # noqa: BLE001
                    print(f"[sink-ts] erreur d'insertion ({e}) ; rollback + reconnexion", flush=True)
                    try:
                        pg.rollback()
                    except Exception:  # noqa: BLE001
                        pass
                    pg = connect_pg()
    finally:
        consumer.close()
        if pg:
            pg.close()
        print(f"[sink-ts] arrêt propre, {total} événements insérés", flush=True)


if __name__ == "__main__":
    main()
