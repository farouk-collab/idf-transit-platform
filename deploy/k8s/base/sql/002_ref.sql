-- Recherche de stations insensible aux accents (« chatelet » trouve « Châtelet »).
CREATE EXTENSION IF NOT EXISTS unaccent;

-- Référentiel issu du GTFS IDFM (chargé par Dagster) et météo horaire (Open-Meteo).
-- Idempotent : rejoué par Dagster à chaque exécution.
CREATE SCHEMA IF NOT EXISTS ref;
CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS ref.lines (
    route_id    TEXT PRIMARY KEY,        -- ex. IDFM:C01742
    line_ref    TEXT NOT NULL,           -- ex. C01742 (même code que les événements temps réel)
    short_name  TEXT,
    long_name   TEXT,
    mode        TEXT NOT NULL,           -- tram | metro | rail
    color       TEXT
);

CREATE TABLE IF NOT EXISTS ref.stops (
    stop_id         TEXT PRIMARY KEY,
    name            TEXT,
    lat             DOUBLE PRECISION,
    lon             DOUBLE PRECISION,
    location_type   SMALLINT,
    parent_station  TEXT
);

CREATE TABLE IF NOT EXISTS ref.timetable (
    service_date    DATE     NOT NULL,
    route_id        TEXT     NOT NULL,
    trip_id         TEXT     NOT NULL,
    direction_id    SMALLINT,
    headsign        TEXT,
    stop_id         TEXT     NOT NULL,
    stop_sequence   INTEGER  NOT NULL,
    arrival_s       INTEGER  NOT NULL,   -- secondes depuis minuit du jour de service (peut dépasser 86400)
    departure_s     INTEGER  NOT NULL
);
CREATE INDEX IF NOT EXISTS timetable_day_route ON ref.timetable (service_date, route_id);
CREATE INDEX IF NOT EXISTS timetable_day_stop ON ref.timetable (service_date, stop_id, departure_s);
-- Terminus d'une course (dernier arrêt) pour l'affichage des départs.
CREATE INDEX IF NOT EXISTS timetable_trip ON ref.timetable (service_date, trip_id, stop_sequence DESC);

CREATE TABLE IF NOT EXISTS raw.weather_hourly (
    zone            TEXT        NOT NULL,
    time            TIMESTAMPTZ NOT NULL,
    temperature_2m  REAL,
    precipitation   REAL,       -- mm
    snowfall        REAL,       -- cm
    wind_speed_10m  REAL,       -- km/h
    weather_code    SMALLINT,   -- code WMO
    PRIMARY KEY (zone, time)
);
