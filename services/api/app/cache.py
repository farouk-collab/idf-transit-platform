"""Cache Redis des réponses de lecture (TTL court : les données changent chaque minute)."""
import json
from collections.abc import Awaitable, Callable

import redis.asyncio as redis


class Cache:
    def __init__(self, client: "redis.Redis | None", ttl_s: int):
        self.client = client
        self.ttl_s = ttl_s
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key(path: str, params: dict) -> str:
        args = "&".join(f"{k}={params[k]}" for k in sorted(params) if params[k] is not None)
        return f"api:{path}?{args}"

    async def get_or_set(self, key: str, compute: Callable[[], Awaitable], ttl_s: int | None = None):
        if self.client is not None:
            try:
                cached = await self.client.get(key)
                if cached is not None:
                    self.hits += 1
                    return json.loads(cached)
            except Exception:  # noqa: BLE001 — Redis indisponible : on sert sans cache
                pass
        self.misses += 1
        value = await compute()
        if self.client is not None:
            try:
                await self.client.set(key, json.dumps(value, default=str), ex=ttl_s or self.ttl_s)
            except Exception:  # noqa: BLE001
                pass
        return value
