"""Réseaux en mémoire pour le calcul d'itinéraires : un par jour de service, chargé à la demande.

Le chargement (≈ 3 millions d'horaires) et la construction prennent une trentaine de secondes :
ils tournent dans un thread, une seule fois par jour, et le réseau du jour est préparé au démarrage.
"""
import asyncio
import logging
import time
from datetime import date

from .router import Network

log = logging.getLogger("api.planner")
KEEP_DAYS = 2


class Planner:
    def __init__(self, repo):
        self.repo = repo
        self.networks: dict[date, Network] = {}
        self.locks: dict[date, asyncio.Lock] = {}
        self.error: str | None = None

    async def network(self, day: date) -> Network | None:
        if day in self.networks:
            return self.networks[day]
        lock = self.locks.setdefault(day, asyncio.Lock())
        async with lock:
            if day in self.networks:
                return self.networks[day]
            t = time.monotonic()
            tt, stops = await self.repo.network_frames(day)
            if tt.empty:
                return None  # horaires de ce jour pas encore chargés par Dagster
            net = await asyncio.to_thread(Network.build, tt, stops)
            del tt
            # Première exécution : compile la boucle numba (mise en cache disque ensuite).
            await asyncio.to_thread(net.search, [0], [1], 8 * 3600)
            self.networks[day] = net
            for old in sorted(self.networks)[:-KEEP_DAYS]:
                del self.networks[old]
            log.info("réseau du %s prêt : %d connexions, %d arrêts (%.0f s)",
                     day, net.connections, len(net.stop_ids), time.monotonic() - t)
            return net

    async def warm(self, day: date) -> None:
        try:
            await self.network(day)
            self.error = None
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            log.warning("préparation du réseau du %s impossible : %s", day, e)
