-- Sorties du job Flink (E3), écrites par le consommateur sink_timescale.
CREATE TABLE IF NOT EXISTS raw.line_status (
    line_ref      TEXT        NOT NULL,
    line_name     TEXT,
    window_start  TIMESTAMPTZ NOT NULL,
    window_end    TIMESTAMPTZ NOT NULL,
    passages      INTEGER,
    served        INTEGER,
    skipped       INTEGER,
    avg_delay_s   REAL,
    max_delay_s   INTEGER,
    late_share    REAL,
    state         TEXT        NOT NULL,   -- normal | ralenti | perturbe | interrompu
    reason        TEXT,
    PRIMARY KEY (line_ref, window_end)
);
SELECT create_hypertable('raw.line_status', 'window_end', chunk_time_interval => INTERVAL '1 day',
                         if_not_exists => TRUE);

CREATE TABLE IF NOT EXISTS raw.stop_alerts (
    line_ref      TEXT        NOT NULL,
    line_name     TEXT,
    stop_id       TEXT        NOT NULL,
    stop_name     TEXT,
    window_start  TIMESTAMPTZ NOT NULL,
    window_end    TIMESTAMPTZ NOT NULL,
    skipped       INTEGER,
    PRIMARY KEY (line_ref, stop_id, window_end)
);
