"""Accès PostgreSQL / TimescaleDB (psycopg 3, asynchrone, pool de connexions).

Toutes les requêtes de l'API sont ici : les routes restent lisibles et les tests remplacent ce
dépôt par un faux, sans base de données.
"""
import io

import pandas as pd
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


ACTIVE_MODES = ("walk", "bike")  # tronçons sans véhicule, déjà complets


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
            -- Sans filtre : le réseau suivi en direct (pas les ~1 900 lignes de bus, servies via /journeys)
            WHERE l.short_name <> 'TER' AND (%(mode)s::text IS NULL AND l.mode <> 'bus' OR l.mode = %(mode)s)
            ORDER BY l.mode, l.short_name
        """, {"mode": mode})

    async def line_name(self, line_ref: str) -> str:
        """Nom voyageur (« RER A », « Métro 14 », « Tram T7 ») à partir du référentiel GTFS."""
        rows = await self._fetch("""
            SELECT CASE mode WHEN 'metro' THEN 'Métro ' || short_name
                             WHEN 'rail' THEN (CASE WHEN short_name IN ('A','B','C','D','E') THEN 'RER ' ELSE 'Train ' END)
                                              || short_name
                             WHEN 'bus' THEN 'Bus ' || short_name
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
                   dest.name AS destination,  -- terminus réel (le headsign RER est un code mission)
                   (make_interval(secs => t.departure_s))::text AS departure_time  -- ex. 12:38:50 (25:10:00 après minuit)
            FROM now_paris n
            JOIN ref.timetable t ON t.service_date = n.d AND t.stop_id = %(s)s AND t.departure_s >= n.s
            LEFT JOIN ref.lines l ON l.route_id = t.route_id
            LEFT JOIN LATERAL (
                SELECT st.name FROM ref.timetable z JOIN ref.stops st ON st.stop_id = z.stop_id
                WHERE z.service_date = t.service_date AND z.trip_id = t.trip_id
                ORDER BY z.stop_sequence DESC LIMIT 1
            ) dest ON true
            ORDER BY t.departure_s LIMIT %(n)s
        """, {"s": stop_id, "n": limit})

    # --- itinéraires (horaires théoriques GTFS du jour) ---
    async def journeys(self, origin: str, destination: str, limit: int = 3) -> list[dict]:
        """Trajets entre deux stations (par nom) : directs, puis avec une correspondance.
        Correspondance : même nom de station, autre ligne, 3 à 30 min d'attente."""
        params = {"o": origin, "d": destination, "n": limit}
        direct = await self._fetch("""
            WITH n AS (
                SELECT (now() AT TIME ZONE 'Europe/Paris')::date AS d,
                       extract(epoch FROM (now() AT TIME ZONE 'Europe/Paris')::time)::int AS s
            ),
            o AS (SELECT stop_id FROM ref.stops WHERE name = %(o)s AND location_type = 0),
            dd AS (SELECT stop_id FROM ref.stops WHERE name = %(d)s AND location_type = 0)
            SELECT * FROM (
                -- Une option par ligne : la course qui arrive le plus tôt.
                SELECT DISTINCT ON (a.route_id)
                       a.service_date, a.trip_id, a.route_id, a.stop_sequence AS seq_from, b.stop_sequence AS seq_to,
                       a.departure_s, b.arrival_s
                FROM n
                JOIN ref.timetable a ON a.service_date = n.d AND a.departure_s BETWEEN n.s AND n.s + 7200
                                    AND a.stop_id IN (SELECT stop_id FROM o)
                JOIN ref.timetable b ON b.service_date = a.service_date AND b.trip_id = a.trip_id
                                    AND b.stop_sequence > a.stop_sequence AND b.stop_id IN (SELECT stop_id FROM dd)
                ORDER BY a.route_id, b.arrival_s
            ) best
            ORDER BY arrival_s LIMIT %(n)s
        """, params)
        options = [{"legs": [dict(r)]} for r in direct]
        if len(options) < limit:
            transfers = await self._fetch("""
                WITH n AS (
                    SELECT (now() AT TIME ZONE 'Europe/Paris')::date AS d,
                           extract(epoch FROM (now() AT TIME ZONE 'Europe/Paris')::time)::int AS s
                ),
                o AS (SELECT stop_id FROM ref.stops WHERE name = %(o)s AND location_type = 0),
                dd AS (SELECT stop_id FROM ref.stops WHERE name = %(d)s AND location_type = 0),
                leg1 AS (
                    SELECT a.service_date, a.trip_id, a.route_id, a.stop_sequence AS seq_from, a.departure_s,
                           x.stop_sequence AS seq_to, x.arrival_s, sx.name AS hub
                    FROM n
                    JOIN ref.timetable a ON a.service_date = n.d AND a.departure_s BETWEEN n.s AND n.s + 3600
                                        AND a.stop_id IN (SELECT stop_id FROM o)
                    JOIN ref.timetable x ON x.service_date = a.service_date AND x.trip_id = a.trip_id
                                        AND x.stop_sequence > a.stop_sequence
                    JOIN ref.stops sx ON sx.stop_id = x.stop_id
                ),
                leg2 AS (
                    SELECT z.service_date, z.trip_id, z.route_id, y.stop_sequence AS seq_from, y.departure_s,
                           z.stop_sequence AS seq_to, z.arrival_s, sy.name AS hub
                    FROM n
                    JOIN ref.timetable z ON z.service_date = n.d AND z.arrival_s BETWEEN n.s AND n.s + 10800
                                        AND z.stop_id IN (SELECT stop_id FROM dd)
                    JOIN ref.timetable y ON y.service_date = z.service_date AND y.trip_id = z.trip_id
                                        AND y.stop_sequence < z.stop_sequence
                    JOIN ref.stops sy ON sy.stop_id = y.stop_id
                )
                SELECT DISTINCT ON (l1.route_id, l2.route_id)
                       l1.service_date, l1.trip_id AS t1, l1.route_id AS r1, l1.seq_from AS f1, l1.seq_to AS e1,
                       l1.departure_s AS dep1, l1.arrival_s AS arr1,
                       l2.trip_id AS t2, l2.route_id AS r2, l2.seq_from AS f2, l2.seq_to AS e2,
                       l2.departure_s AS dep2, l2.arrival_s AS arr2, l1.hub
                FROM leg1 l1
                JOIN leg2 l2 ON l2.hub = l1.hub AND l2.route_id <> l1.route_id
                            AND l2.departure_s BETWEEN l1.arrival_s + 180 AND l1.arrival_s + 1800
                WHERE l1.hub NOT IN (%(o)s, %(d)s)
                ORDER BY l1.route_id, l2.route_id, l2.arrival_s
            """, params)
            transfers = sorted(transfers, key=lambda r: r["arr2"])[: limit - len(options)]
            for r in transfers:
                options.append({"legs": [
                    {"service_date": r["service_date"], "trip_id": r["t1"], "route_id": r["r1"], "seq_from": r["f1"],
                     "seq_to": r["e1"], "departure_s": r["dep1"], "arrival_s": r["arr1"]},
                    {"service_date": r["service_date"], "trip_id": r["t2"], "route_id": r["r2"], "seq_from": r["f2"],
                     "seq_to": r["e2"], "departure_s": r["dep2"], "arrival_s": r["arr2"]},
                ]})
        return await self.expand_legs(options)

    async def network_frames(self, day) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Horaires d'un jour et arrêts, lus en COPY (≈ 3 millions de lignes) pour le calcul en mémoire."""
        tt = await self._copy_frame(
            "SELECT trip_id, route_id, stop_id, stop_sequence, arrival_s, departure_s FROM ref.timetable "
            "WHERE service_date = %s", (day,),
            ["trip_id", "route_id", "stop_id", "stop_sequence", "arrival_s", "departure_s"])
        stops = await self._copy_frame("SELECT stop_id, name, lat, lon FROM ref.stops WHERE location_type = 0",
                                       (), ["stop_id", "name", "lat", "lon"])
        return tt, stops

    async def _copy_frame(self, sql: str, params: tuple, names: list[str]) -> pd.DataFrame:
        buf = io.BytesIO()
        async with self.pool.connection() as conn, conn.cursor() as cur:
            async with cur.copy(f"COPY ({sql}) TO STDOUT WITH (FORMAT csv)", params) as cp:
                async for data in cp:
                    buf.write(data)
        buf.seek(0)
        text_cols = {n: str for n in names if n.endswith("_id") or n == "name"}
        return pd.read_csv(buf, names=names, dtype=text_cols, keep_default_na=False, na_values={"lat": [""], "lon": [""]})

    async def expand_legs(self, options: list[dict]) -> list[dict]:
        """Complète les tronçons en transport (arrêts desservis, ligne, terminus) ; la marche est déjà complète."""
        for option in options:
            for leg in option["legs"]:
                if leg.get("mode") in ACTIVE_MODES:
                    continue
                leg["stops"] = await self._fetch("""
                    SELECT st.stop_id, st.name, st.lat, st.lon, z.arrival_s, z.departure_s
                    FROM ref.timetable z JOIN ref.stops st ON st.stop_id = z.stop_id
                    WHERE z.service_date = %(d)s AND z.trip_id = %(t)s AND z.stop_sequence BETWEEN %(a)s AND %(b)s
                    ORDER BY z.stop_sequence
                """, {"d": leg["service_date"], "t": leg["trip_id"], "a": leg["seq_from"], "b": leg["seq_to"]})
                meta = await self._fetch("""
                    SELECT l.line_ref, l.short_name, l.mode, l.color,
                           (SELECT st.name FROM ref.timetable z JOIN ref.stops st ON st.stop_id = z.stop_id
                            WHERE z.service_date = %(d)s AND z.trip_id = %(t)s ORDER BY z.stop_sequence DESC LIMIT 1) AS destination
                    FROM ref.lines l WHERE l.route_id = %(r)s
                """, {"d": leg["service_date"], "t": leg["trip_id"], "r": leg["route_id"]})
                leg.update(meta[0] if meta else {"line_ref": None, "short_name": None, "mode": None, "color": None,
                                                 "destination": None})
                leg.pop("service_date", None)
        return options

    async def station_point(self, name: str) -> tuple[float, float] | None:
        # Des arrêts homonymes existent ailleurs en Île-de-France (« Châtelet » à Chatou, en Seine-et-Marne…) :
        # on garde le groupe le plus dense (quais à moins d'environ 1 km les uns des autres), pas la moyenne de tous.
        rows = await self._fetch("""
            WITH s AS (SELECT lat, lon FROM ref.stops
                       WHERE name = %(n)s AND location_type = 0 AND lat IS NOT NULL),
            best AS (SELECT a.lat, a.lon FROM s a
                     ORDER BY (SELECT count(*) FROM s b
                               WHERE abs(a.lat - b.lat) < 0.009 AND abs(a.lon - b.lon) < 0.013) DESC
                     LIMIT 1)
            SELECT avg(s.lat) AS lat, avg(s.lon) AS lon FROM s, best
            WHERE abs(s.lat - best.lat) < 0.009 AND abs(s.lon - best.lon) < 0.013
        """, {"n": name})
        return (float(rows[0]["lat"]), float(rows[0]["lon"])) if rows and rows[0]["lat"] is not None else None

    async def reliability(self, line_refs: list[str], hour: int) -> dict[str, dict]:
        """Fiabilité historique d'une ligne à une heure donnée (dbt) et son état en direct (Flink)."""
        if not line_refs:
            return {}
        rows = await self._fetch("""
            WITH hist AS (
                SELECT line_ref,
                       sum(passages)                                          AS passages,
                       sum(on_time_rate * passages) / nullif(sum(passages), 0) AS on_time_rate,
                       sum(service_rate * passages) / nullif(sum(passages), 0) AS service_rate,
                       sum(avg_delay_s * passages) / nullif(sum(passages), 0)  AS avg_delay_s
                FROM marts.fct_line_punctuality_hourly
                WHERE line_ref = ANY(%(l)s) AND hour_paris = %(h)s
                GROUP BY line_ref
            ),
            live AS (
                SELECT DISTINCT ON (line_ref) line_ref, state, reason
                FROM raw.line_status WHERE line_ref = ANY(%(l)s)
                ORDER BY line_ref, window_end DESC
            ),
            incidents AS (
                SELECT line_ref, count(*) AS open_disruptions,
                       string_agg(DISTINCT category, ',') AS categories
                FROM staging.stg_disruptions
                WHERE line_ref = ANY(%(l)s) AND last_status IN ('open', 'announced')
                  AND (ended_at IS NULL OR ended_at > now())
                GROUP BY line_ref
            )
            SELECT l.line_ref, h.passages, h.on_time_rate, h.service_rate, h.avg_delay_s,
                   v.state, v.reason, i.open_disruptions, i.categories
            FROM unnest(%(l)s::text[]) AS l(line_ref)
            LEFT JOIN hist h USING (line_ref)
            LEFT JOIN live v USING (line_ref)
            LEFT JOIN incidents i USING (line_ref)
        """, {"l": list(set(line_refs)), "h": hour})
        return {r["line_ref"]: r for r in rows}

    async def search_stops(self, q: str, limit: int) -> list[dict]:
        return await self._fetch("""
            -- Une ligne par station (ses quais regroupés dans stop_ids), seulement celles desservies
            -- aujourd'hui par le réseau suivi ; insensible aux accents ; nom exact puis préfixe d'abord.
            SELECT min(s.stop_id) AS stop_id, s.name, avg(s.lat) AS lat, avg(s.lon) AS lon,
                   array_agg(s.stop_id ORDER BY s.stop_id) AS stop_ids
            FROM ref.stops s
            WHERE unaccent(s.name) ILIKE unaccent(%(q)s) AND s.location_type = 0
              AND EXISTS (SELECT 1 FROM ref.timetable t
                          WHERE t.service_date = (now() AT TIME ZONE 'Europe/Paris')::date AND t.stop_id = s.stop_id)
            GROUP BY s.name
            ORDER BY lower(unaccent(s.name)) = lower(unaccent(%(raw)s)) DESC,
                     unaccent(s.name) ILIKE unaccent(%(prefix)s) DESC, count(*) DESC, s.name
            LIMIT %(n)s
        """, {"q": f"%{q}%", "raw": q, "prefix": f"{q}%", "n": limit})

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
