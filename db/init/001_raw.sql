-- Couche « raw » : les événements tels qu'ingérés, sans transformation (dbt s'en charge en E4).
CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.passages (
    event_id        TEXT        NOT NULL,
    source          TEXT        NOT NULL,          -- simulator | prim
    status          TEXT        NOT NULL DEFAULT 'served',  -- served | skipped (arrêt non desservi)
    disruption_id   TEXT,                          -- perturbation qui explique le retard / la suppression
    line_ref        TEXT        NOT NULL,          -- code ligne IDFM (ex. C01742 = RER A)
    line_name       TEXT,
    mode            TEXT,
    trip_id         TEXT        NOT NULL,
    direction       SMALLINT,
    destination     TEXT,
    stop_id         TEXT        NOT NULL,
    stop_name       TEXT,
    lat             DOUBLE PRECISION,
    lon             DOUBLE PRECISION,
    scheduled_time  TIMESTAMPTZ NOT NULL,          -- heure théorique
    expected_time   TIMESTAMPTZ NOT NULL,          -- heure prévue / réelle
    delay_s         INTEGER     NOT NULL,          -- expected - scheduled, en secondes
    event_time      TIMESTAMPTZ NOT NULL,          -- moment où l'événement a été émis
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- La clé d'unicité doit contenir la colonne de partitionnement (contrainte TimescaleDB).
    UNIQUE (event_id, scheduled_time)
);

SELECT create_hypertable('raw.passages', 'scheduled_time', chunk_time_interval => INTERVAL '1 day',
                         if_not_exists => TRUE);
CREATE INDEX IF NOT EXISTS passages_line_time ON raw.passages (line_ref, scheduled_time DESC);
CREATE INDEX IF NOT EXISTS passages_stop_time ON raw.passages (stop_id, scheduled_time DESC);

-- Agrégat continu : ponctualité par ligne et par tranche de 5 minutes (alimente l'API et la carte).
CREATE MATERIALIZED VIEW IF NOT EXISTS raw.punctuality_5min
WITH (timescaledb.continuous) AS
SELECT time_bucket('5 minutes', scheduled_time) AS bucket,
       line_ref,
       count(*)                                    AS passages,
       avg(delay_s)::NUMERIC(8,1)                  AS avg_delay_s,
       percentile_cont(0.9) WITHIN GROUP (ORDER BY delay_s) AS p90_delay_s,
       avg((delay_s <= 180)::INT)::NUMERIC(5,3)    AS on_time_rate,  -- à l'heure = moins de 3 min de retard
       count(*) FILTER (WHERE status = 'skipped')  AS skipped_stops
FROM raw.passages
GROUP BY bucket, line_ref
WITH NO DATA;

SELECT add_continuous_aggregate_policy('raw.punctuality_5min',
    start_offset => INTERVAL '1 day', end_offset => INTERVAL '1 minute',
    schedule_interval => INTERVAL '1 minute', if_not_exists => TRUE);

-- Journal relationnel des perturbations (le document complet vit dans MongoDB) :
-- permet à dbt et au modèle ML de joindre passages et perturbations par période.
CREATE TABLE IF NOT EXISTS raw.disruption_events (
    disruption_id   TEXT        NOT NULL,
    status          TEXT        NOT NULL,          -- announced | open | closed
    source          TEXT        NOT NULL,
    line_ref        TEXT        NOT NULL,
    category        TEXT        NOT NULL,          -- travaux, greve, manifestation, accident_personne…
    planned         BOOLEAN     NOT NULL,
    effect          TEXT        NOT NULL,          -- delay | interrupted | stations_closed | reduced_service
    severity        TEXT,
    service_ratio   REAL,
    stop_from       TEXT,
    stop_to         TEXT,
    message         TEXT,
    announced_time  TIMESTAMPTZ,
    start_time      TIMESTAMPTZ NOT NULL,
    end_time        TIMESTAMPTZ,
    event_time      TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (disruption_id, status)
);
