"""Accès PostgreSQL / TimescaleDB (psycopg 3, asynchrone, pool de connexions).

Toutes les requêtes de l'API sont ici : les routes restent lisibles et les tests remplacent ce
dépôt par un faux, sans base de données.
"""
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

USERS_DDL = """
CREATE SCHEMA IF NOT EXISTS api;
CREATE TABLE IF NOT EXISTS api.users (
    username      TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('viewer', 'operator')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


class Repository:
    def __init__(self, dsn: str):
        # check : une connexion coupée (redémarrage de la base…) est détectée avant usage, pas après un délai.
        self.pool = AsyncConnectionPool(dsn, min_size=1, max_size=10, open=False, timeout=10,
                                        check=AsyncConnectionPool.check_connection,
                                        kwargs={"row_factory": dict_row, "autocommit": True})

    async def open(self) -> None:
        await self.pool.open(wait=True, timeout=60)
        await self._exec(USERS_DDL)

    async def close(self) -> None:
        await self.pool.close()

    async def _fetch(self, sql: str, params: dict | None = None) -> list[dict]:
        async with self.pool.connection() as conn:
            cur = await conn.execute(sql, params or {})
            return await cur.fetchall()

    async def _exec(self, sql: str, params: dict | None = None) -> None:
        async with self.pool.connection() as conn:
            await conn.execute(sql, params or {})

    # --- utilisateurs ---
    async def get_user(self, username: str) -> dict | None:
        rows = await self._fetch("SELECT * FROM api.users WHERE username = %(u)s", {"u": username})
        return rows[0] if rows else None

    async def ensure_user(self, username: str, password_hash: str, role: str) -> None:
        await self._exec("INSERT INTO api.users (username, password_hash, role) VALUES (%(u)s, %(h)s, %(r)s) "
                         "ON CONFLICT (username) DO NOTHING", {"u": username, "h": password_hash, "r": role})

    # --- lignes ---
    async def lines(self, mode: str | None = None) -> list[dict]:
        return await self._fetch("""
            SELECT l.line_ref, l.short_name, l.long_name, l.mode, l.color,
                   s.state, s.reason, s.avg_delay_s, s.skipped, s.window_end AS state_at
            FROM ref.lines l
            LEFT JOIN LATERAL (
                SELECT * FROM raw.line_status st WHERE st.line_ref = l.line_ref ORDER BY window_end DESC LIMIT 1
            ) s ON true
            WHERE l.short_name <> 'TER' AND (%(mode)s::text IS NULL OR l.mode = %(mode)s)
            ORDER BY l.mode, l.short_name
        """, {"mode": mode})

    async def line_name(self, line_ref: str) -> str:
        """Nom voyageur (« RER A », « Métro 14 », « Tram T7 ») à partir du référentiel GTFS."""
        rows = await self._fetch("""
            SELECT CASE mode WHEN 'metro' THEN 'Métro ' || short_name
                             WHEN 'rail' THEN (CASE WHEN short_name IN ('A','B','C','D','E') THEN 'RER ' ELSE 'Train ' END)
                                              || short_name
                             ELSE CASE WHEN upper(short_name) LIKE '%%VAL' THEN short_name ELSE 'Tram ' || short_name END
                   END AS name
            FROM ref.lines WHERE line_ref = %(l)s LIMIT 1
        """, {"l": line_ref})
        return rows[0]["name"] if rows else line_ref

    async def line_status_history(self, line_ref: str, limit: int) -> list[dict]:
        return await self._fetch("""
            SELECT window_start, window_end, passages, served, skipped, avg_delay_s, max_delay_s,
                   late_share, state, reason
            FROM raw.line_status WHERE line_ref = %(l)s ORDER BY window_end DESC LIMIT %(n)s
        """, {"l": line_ref, "n": limit})

    async def punctuality(self, line_ref: str, hours: int) -> list[dict]:
        return await self._fetch("""
            SELECT service_date, hour_paris, passages, served, skipped, avg_delay_s, p90_delay_s,
                   on_time_rate, service_rate, disruptions
            FROM marts.fct_line_punctuality_hourly WHERE line_ref = %(l)s
            ORDER BY service_date DESC, hour_paris DESC LIMIT %(n)s
        """, {"l": line_ref, "n": hours})

    # --- arrêts ---
    async def next_departures(self, stop_id: str, limit: int) -> list[dict]:
        # Horaires théoriques du jour (GTFS) à partir de maintenant, heure de Paris.
        return await self._fetch("""
            WITH now_paris AS (
                SELECT (now() AT TIME ZONE 'Europe/Paris')::date AS d,
                       extract(epoch FROM (now() AT TIME ZONE 'Europe/Paris')::time)::int AS s
            )
            SELECT t.route_id, l.line_ref, l.short_name, l.mode, t.headsign, t.trip_id,
                   (make_interval(secs => t.departure_s))::text AS departure_time  -- ex. 12:38:50 (25:10:00 après minuit)
            FROM now_paris n
            JOIN ref.timetable t ON t.service_date = n.d AND t.stop_id = %(s)s AND t.departure_s >= n.s
            LEFT JOIN ref.lines l ON l.route_id = t.route_id
            ORDER BY t.departure_s LIMIT %(n)s
        """, {"s": stop_id, "n": limit})

    async def search_stops(self, q: str, limit: int) -> list[dict]:
        return await self._fetch("""
            SELECT stop_id, name, lat, lon FROM ref.stops
            WHERE name ILIKE %(q)s AND location_type = 0 ORDER BY name LIMIT %(n)s
        """, {"q": f"%{q}%", "n": limit})

    # --- perturbations ---
    async def disruptions(self, status: str | None, category: str | None, limit: int) -> list[dict]:
        return await self._fetch("""
            SELECT disruption_id, source, line_ref, category, planned, effect, severity, service_ratio,
                   message, last_status, announced_at, started_at, ended_at, duration_min
            FROM staging.stg_disruptions
            WHERE (%(st)s::text IS NULL OR last_status = %(st)s)
              AND (%(cat)s::text IS NULL OR category = %(cat)s)
            ORDER BY started_at DESC LIMIT %(n)s
        """, {"st": status, "cat": category, "n": limit})

    async def category_impact(self) -> list[dict]:
        return await self._fetch("SELECT * FROM marts.fct_category_impact ORDER BY disruptions DESC")

    async def detection_summary(self) -> list[dict]:
        return await self._fetch("SELECT * FROM marts.fct_detection_summary ORDER BY effect")

    # --- ML ---
    async def latest_features(self, line_ref: str, limit: int) -> list[dict]:
        """Dernières lignes du jeu ML pour une ligne : exemple réel à soumettre au modèle."""
        return await self._fetch("""
            SELECT * FROM ml.ml_delay_training WHERE line_ref = %(l)s ORDER BY scheduled_time DESC LIMIT %(n)s
        """, {"l": line_ref, "n": limit})
