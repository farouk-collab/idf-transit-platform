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
from pathlib import Path

import psycopg2
from confluent_kafka import Consumer
from psycopg2.extras import execute_values

from kafka_utils import ensure_topics

TOPIC = os.getenv("PASSAGES_TOPIC", "transit.passages")
DIS_TOPIC = os.getenv("DISRUPTIONS_TOPIC", "transit.disruptions")
STATUS_TOPIC = os.getenv("LINE_STATUS_TOPIC", "transit.line_status")
ALERTS_TOPIC = os.getenv("STOP_ALERTS_TOPIC", "transit.stop_alerts")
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

STATUS_INSERT = (
    "INSERT INTO raw.line_status (line_ref, line_name, window_start, window_end, passages, served, skipped, "
    "avg_delay_s, max_delay_s, late_share, state, reason) VALUES %s ON CONFLICT (line_ref, window_end) DO UPDATE SET "
    "passages = EXCLUDED.passages, served = EXCLUDED.served, skipped = EXCLUDED.skipped, "
    "avg_delay_s = EXCLUDED.avg_delay_s, max_delay_s = EXCLUDED.max_delay_s, late_share = EXCLUDED.late_share, "
    "state = EXCLUDED.state, reason = EXCLUDED.reason"
)
STATUS_TEMPLATE = (
    "(%(line_ref)s, %(line_name)s, to_timestamp(%(window_start)s/1000.0), to_timestamp(%(window_end)s/1000.0), "
    "%(passages)s, %(served)s, %(skipped)s, %(avg_delay_s)s, %(max_delay_s)s, %(late_share)s, %(state)s, %(reason)s)"
)
ALERT_INSERT = (
    "INSERT INTO raw.stop_alerts (line_ref, line_name, stop_id, stop_name, window_start, window_end, skipped) "
    "VALUES %s ON CONFLICT (line_ref, stop_id, window_end) DO UPDATE SET skipped = EXCLUDED.skipped"
)
ALERT_TEMPLATE = (
    "(%(line_ref)s, %(line_name)s, %(stop_id)s, %(stop_name)s, to_timestamp(%(window_start)s/1000.0), "
    "to_timestamp(%(window_end)s/1000.0), %(skipped)s)"
)


def kind(topic: str, event: dict) -> str:
    """Les sorties Flink n'ont pas de champ `type` : on se fie au topic."""
    if topic == STATUS_TOPIC:
        return "line_status"
    if topic == ALERTS_TOPIC:
        return "stop_alert"
    return event["type"]


SQL_DIR = Path(os.getenv("SQL_DIR", "/sql"))


def apply_schema(conn) -> None:
    """Rejoue les scripts SQL idempotents : une base créée avant une nouvelle étape reçoit ses tables."""
    if not SQL_DIR.is_dir():
        return
    conn.autocommit = True  # les agrégats continus refusent d'être créés dans une transaction
    with conn.cursor() as cur:
        for script in sorted(SQL_DIR.glob("*.sql")):
            cur.execute(script.read_text(encoding="utf-8"))
    conn.autocommit = False


def connect_pg():
    while _running:
        try:
            conn = psycopg2.connect(DSN)
            apply_schema(conn)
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
    consumer.subscribe([TOPIC, DIS_TOPIC, STATUS_TOPIC, ALERTS_TOPIC])
    pg = connect_pg()
    buf, last, total = [], time.time(), 0
    print(f"[sink-ts] écoute {TOPIC}, {DIS_TOPIC}, {STATUS_TOPIC}, {ALERTS_TOPIC}", flush=True)
    try:
        while _running:
            msg = consumer.poll(1.0)
            if msg is not None and not msg.error():
                event = json.loads(msg.value())
                event["_kind"] = kind(msg.topic(), event)
                buf.append(event)
            if buf and (len(buf) >= BATCH or time.time() - last >= FLUSH_SEC):
                try:
                    passages = [e for e in buf if e["_kind"] == "passage"]
                    disruptions = [e for e in buf if e["_kind"] == "disruption"]
                    # Plusieurs mises à jour d'une même fenêtre dans un lot : on garde la dernière.
                    statuses = list({(e["line_ref"], e["window_end"]): e for e in buf
                                     if e["_kind"] == "line_status"}.values())
                    alerts = list({(e["line_ref"], e["stop_id"], e["window_end"]): e for e in buf
                                   if e["_kind"] == "stop_alert"}.values())
                    with pg.cursor() as cur:
                        if passages:
                            execute_values(cur, INSERT, passages, template=TEMPLATE)
                        if disruptions:
                            execute_values(cur, DIS_INSERT, disruptions, template=DIS_TEMPLATE)
                        if statuses:
                            execute_values(cur, STATUS_INSERT, statuses, template=STATUS_TEMPLATE)
                        if alerts:
                            execute_values(cur, ALERT_INSERT, alerts, template=ALERT_TEMPLATE)
                    pg.commit()
                    consumer.commit(asynchronous=False)
                    total += len(buf)
                    print(f"[sink-ts] {total} événements en base (+{len(passages)} passages, "
                          f"+{len(disruptions)} perturbations, +{len(statuses)} états de ligne, "
                          f"+{len(alerts)} alertes d'arrêt)", flush=True)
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
