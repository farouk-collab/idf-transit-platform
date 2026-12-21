"""Flux temps réel : Kafka → clients WebSocket de l'API + canal Redis `transit:live`.

Le canal Redis permet au service d'alertes Node.js (E7) et aux autres instances de l'API de
recevoir les mêmes événements sans relire Kafka.
"""
import asyncio
import json
import logging
import uuid

from aiokafka import AIOKafkaConsumer
from fastapi import WebSocket

log = logging.getLogger("api.live")
CHANNEL = "transit:live"
KIND = {"transit.line_status": "line_status", "transit.disruptions": "disruption", "transit.stop_alerts": "stop_alert"}


class LiveHub:
    def __init__(self):
        self.clients: dict[WebSocket, set[str] | None] = {}
        self.sent = 0

    async def connect(self, ws: WebSocket, lines: set[str] | None) -> None:
        await ws.accept()
        self.clients[ws] = lines

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.pop(ws, None)

    async def broadcast(self, message: dict) -> None:
        line = message.get("data", {}).get("line_ref")
        for ws, lines in list(self.clients.items()):
            if lines and line not in lines:
                continue
            try:
                await ws.send_json(message)
                self.sent += 1
            except Exception:  # noqa: BLE001 — client parti
                self.disconnect(ws)


async def kafka_to_hub(bootstrap: str, topics: tuple, hub: LiveHub, redis_client) -> None:
    while True:
        consumer = AIOKafkaConsumer(*topics, bootstrap_servers=bootstrap, auto_offset_reset="latest",
                                    group_id=f"api-live-{uuid.uuid4().hex[:8]}", enable_auto_commit=False)
        try:
            await consumer.start()
            log.info("flux live connecté à Kafka (%s)", ", ".join(topics))
            async for msg in consumer:
                message = {"type": KIND.get(msg.topic, msg.topic), "data": json.loads(msg.value)}
                await hub.broadcast(message)
                if redis_client is not None:
                    try:
                        await redis_client.publish(CHANNEL, json.dumps(message))
                    except Exception:  # noqa: BLE001
                        pass
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            log.warning("flux live interrompu (%s), reconnexion dans 5 s", e)
            await asyncio.sleep(5)
        finally:
            await consumer.stop()
