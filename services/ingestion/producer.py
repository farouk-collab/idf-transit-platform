"""Producteur : source temps réel (PRIM si un jeton est configuré, sinon simulateur) → Kafka.

- `transit.passages`    : un message par passage (prévu vs théorique) à un arrêt ;
- `transit.disruptions` : ouverture / clôture des perturbations.

La clé Kafka est le code de ligne : tous les événements d'une ligne vont dans la même
partition, donc restent ordonnés pour les traitements en flux (Flink, étape E3).
"""
import json
import os
import signal
import time

from confluent_kafka import Producer

from kafka_utils import ensure_topics
from reference import LINES, LINES_BY_REF
from simulator import Simulator

BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "kafka:9092")
PASSAGES_TOPIC = os.getenv("PASSAGES_TOPIC", "transit.passages")
DISRUPTIONS_TOPIC = os.getenv("DISRUPTIONS_TOPIC", "transit.disruptions")
PRIM_API_KEY = os.getenv("PRIM_API_KEY", "").strip()
PRIM_POLL_S = int(os.getenv("PRIM_POLL_SECONDS", "60"))
SIM_TICK_S = float(os.getenv("SIM_TICK_SECONDS", "1"))
SIM_SPEED = float(os.getenv("SIM_SPEED", "1"))  # 10 = 10 s simulées par seconde réelle
SIM_RAIN_MM = float(os.getenv("SIM_RAIN_MM", "0"))

_running = True


def _stop(*_):
    global _running
    _running = False


signal.signal(signal.SIGINT, _stop)
signal.signal(signal.SIGTERM, _stop)


def topic_for(event: dict) -> str:
    return PASSAGES_TOPIC if event["type"] == "passage" else DISRUPTIONS_TOPIC


def publish(producer: Producer, events: list[dict]) -> None:
    for event in events:
        producer.produce(topic_for(event), key=event["line_ref"], value=json.dumps(event, ensure_ascii=False))
        producer.poll(0)
    producer.flush(10)


def run_simulator(producer: Producer) -> None:
    sim = Simulator(rain_mm=SIM_RAIN_MM)
    sim_ms = int(time.time() * 1000)
    total = 0
    print(f"[producer] mode simulateur (vitesse x{SIM_SPEED}, pluie {SIM_RAIN_MM} mm)", flush=True)
    while _running:
        sim_ms += int(SIM_TICK_S * SIM_SPEED * 1000)
        events = sim.advance(sim_ms)
        publish(producer, events)
        total += len(events)
        if events:
            n_dis = sum(e["type"] == "disruption" for e in events)
            print(f"[producer] {total} événements (+{len(events)}, dont {n_dis} perturbations)", flush=True)
        time.sleep(SIM_TICK_S)


def run_prim(producer: Producer) -> None:
    from prim import PrimClient, parse_estimated_timetable, parse_general_message

    client = PrimClient(PRIM_API_KEY)
    names = {code: line.name for code, line in LINES_BY_REF.items()}
    print(f"[producer] mode PRIM, {len(LINES)} lignes, interrogation toutes les {PRIM_POLL_S}s", flush=True)
    while _running:
        now_ms = int(time.time() * 1000)
        for line in LINES:
            try:
                events = parse_estimated_timetable(client.estimated_timetable(line.line_ref), now_ms, names)
                events += parse_general_message(client.general_message(line.line_ref), now_ms)
                publish(producer, events)
                print(f"[producer] {line.name} : {len(events)} événements PRIM", flush=True)
            except Exception as e:  # noqa: BLE001 — une ligne en échec ne doit pas arrêter les autres
                print(f"[producer] {line.name} : erreur PRIM ({e})", flush=True)
        for _ in range(PRIM_POLL_S):
            if not _running:
                break
            time.sleep(1)


def main() -> None:
    ensure_topics(BOOTSTRAP)
    producer = Producer({"bootstrap.servers": BOOTSTRAP, "linger.ms": 50, "enable.idempotence": True})
    try:
        run_prim(producer) if PRIM_API_KEY else run_simulator(producer)
    finally:
        producer.flush(10)
        print("[producer] arrêt propre", flush=True)


if __name__ == "__main__":
    main()
