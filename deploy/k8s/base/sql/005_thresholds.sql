-- Table des seuils de détection lue par Flink (jointure JDBC). Créée vide au démarrage pour que
-- le job tourne avant le premier passage de dbt (il applique alors les règles fixes par défaut) ;
-- dbt la remplace ensuite par les seuils appris (modèle marts.line_hour_thresholds).
CREATE SCHEMA IF NOT EXISTS marts;

CREATE TABLE IF NOT EXISTS marts.line_hour_thresholds (
    line_ref          text    NOT NULL,
    hour_paris        integer NOT NULL,
    source            text,
    calm_windows      bigint,
    slow_delay_s      integer,
    disrupted_delay_s integer,
    late_share_max    double precision,
    PRIMARY KEY (line_ref, hour_paris)
);
