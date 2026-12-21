-- Job Flink SQL : état de chaque ligne en continu et détection automatique d'incidents.
--
-- Entrée  : transit.passages (un événement par passage à un arrêt, horodaté par l'heure prévue).
-- Sorties : transit.line_status  (fenêtre glissante de 10 min, recalculée chaque minute, par ligne)
--           transit.stop_alerts  (arrêts non desservis à répétition, fenêtre de 5 min)
--
-- La détection ne lit PAS les perturbations déclarées : elle déduit l'incident des passages eux-mêmes
-- (retards, arrêts supprimés). On pourra ensuite mesurer, dans dbt, si elle repère les incidents
-- déclarés et avec quel délai.
--
-- Seuils : appris par dbt pour chaque ligne et chaque heure (marts.line_hour_thresholds), lus par
-- une jointure de recherche JDBC mise en cache une heure. Une ligne est donc « ralentie » quand
-- elle sort de SON retard habituel à CETTE heure (la pointe de 8 h n'est plus une alerte). Sans
-- seuil appris, les règles fixes d'origine s'appliquent (120 s / 300 s / 50 %).

SET 'pipeline.name' = 'idf-line-status';
SET 'table.local-time-zone' = 'UTC';
SET 'execution.checkpointing.interval' = '30 s';
SET 'table.exec.source.idle-timeout' = '30 s';

CREATE TABLE passages (
    event_id        STRING,
    status          STRING,
    disruption_id   STRING,
    line_ref        STRING,
    line_name       STRING,
    `mode`          STRING,
    stop_id         STRING,
    stop_name       STRING,
    scheduled_time  BIGINT,
    expected_time   BIGINT,
    delay_s         INT,
    ts AS TO_TIMESTAMP_LTZ(expected_time, 3),
    WATERMARK FOR ts AS ts - INTERVAL '30' SECOND
) WITH (
    'connector' = 'kafka',
    'topic' = 'transit.passages',
    'properties.bootstrap.servers' = 'kafka:9092',
    'properties.group.id' = 'flink-line-status',
    'scan.startup.mode' = 'group-offsets',
    'properties.auto.offset.reset' = 'latest',
    'format' = 'json',
    'json.ignore-parse-errors' = 'true'
);

CREATE TABLE line_status (
    line_ref        STRING,
    line_name       STRING,
    window_start    BIGINT,
    window_end      BIGINT,
    passages        BIGINT,
    served          BIGINT,
    skipped         BIGINT,
    avg_delay_s     DOUBLE,
    max_delay_s     INT,
    late_share      DOUBLE,
    state           STRING,
    reason          STRING
) WITH (
    'connector' = 'kafka',
    'topic' = 'transit.line_status',
    'properties.bootstrap.servers' = 'kafka:9092',
    'key.format' = 'raw',
    'key.fields' = 'line_ref',
    'value.format' = 'json'
);

CREATE TABLE stop_alerts (
    line_ref        STRING,
    line_name       STRING,
    stop_id         STRING,
    stop_name       STRING,
    window_start    BIGINT,
    window_end      BIGINT,
    skipped         BIGINT
) WITH (
    'connector' = 'kafka',
    'topic' = 'transit.stop_alerts',
    'properties.bootstrap.servers' = 'kafka:9092',
    'key.format' = 'raw',
    'key.fields' = 'line_ref',
    'value.format' = 'json'
);

-- Seuils appris par dbt (identifiants injectés par supervise.sh depuis l'environnement).
CREATE TABLE thresholds (
    line_ref          STRING,
    hour_paris        INT,
    slow_delay_s      INT,
    disrupted_delay_s INT,
    late_share_max    DOUBLE,
    PRIMARY KEY (line_ref, hour_paris) NOT ENFORCED
) WITH (
    'connector' = 'jdbc',
    'url' = '__PG_URL__',
    'table-name' = 'marts.line_hour_thresholds',
    'username' = '__PG_USER__',
    'password' = '__PG_PASSWORD__',
    'lookup.cache' = 'PARTIAL',
    'lookup.partial-cache.expire-after-write' = '1 h',
    'lookup.partial-cache.max-rows' = '5000',
    'lookup.max-retries' = '3'
);

-- Vue des indicateurs par ligne sur fenêtre glissante (HOP 10 min, pas de 1 min).
CREATE TEMPORARY VIEW line_window AS
SELECT
    line_ref,
    MAX(line_name)                                                     AS line_name,
    window_start,
    window_end,
    COUNT(*)                                                           AS passages,
    SUM(CASE WHEN status = 'served' THEN 1 ELSE 0 END)                 AS served,
    SUM(CASE WHEN status = 'skipped' THEN 1 ELSE 0 END)                AS skipped,
    AVG(CAST(CASE WHEN status = 'served' THEN delay_s END AS DOUBLE))  AS avg_delay_s,
    MAX(delay_s)                                                       AS max_delay_s,
    AVG(CASE WHEN status = 'served' AND delay_s > 180 THEN 1.0 WHEN status = 'served' THEN 0.0 END) AS late_share
FROM TABLE(HOP(TABLE passages, DESCRIPTOR(ts), INTERVAL '1' MINUTE, INTERVAL '10' MINUTE))
GROUP BY line_ref, window_start, window_end;

-- Heure de Paris de la fin de fenêtre + temps de traitement (requis par la jointure de recherche).
CREATE TEMPORARY VIEW line_window_pt AS
SELECT
    *,
    HOUR(TO_TIMESTAMP(CONVERT_TZ(DATE_FORMAT(window_end, 'yyyy-MM-dd HH:mm:ss'), 'UTC', 'Europe/Paris'))) AS hour_paris,
    PROCTIME() AS proc_time
FROM line_window;

-- Chaque fenêtre avec les seuils de sa ligne à cette heure (règles fixes si aucun seuil appris).
CREATE TEMPORARY VIEW line_eval AS
SELECT
    w.*,
    CAST(COALESCE(t.slow_delay_s, 120) AS DOUBLE)      AS slow_s,
    CAST(COALESCE(t.disrupted_delay_s, 300) AS DOUBLE) AS disrupted_s,
    COALESCE(t.late_share_max, 0.5)                    AS late_max
FROM line_window_pt AS w
LEFT JOIN thresholds FOR SYSTEM_TIME AS OF w.proc_time AS t
  ON t.line_ref = w.line_ref AND t.hour_paris = w.hour_paris;

EXECUTE STATEMENT SET
BEGIN

-- État de la ligne, règles appliquées dans cet ordre :
--   interrompu : plus de 30 % des arrêts non desservis ;
--   perturbé   : arrêts supprimés, ou retard moyen au-delà du seuil « perturbé » de la ligne à
--                cette heure, ou part de trains à +3 min au-delà de son seuil ;
--   ralenti    : retard moyen au-delà du seuil « ralenti » de la ligne à cette heure ;
--   normal     : sinon.
INSERT INTO line_status
SELECT
    line_ref, line_name,
    UNIX_TIMESTAMP(CAST(window_start AS STRING)) * 1000,
    UNIX_TIMESTAMP(CAST(window_end AS STRING)) * 1000,
    passages, served, skipped,
    ROUND(COALESCE(avg_delay_s, 0), 1), max_delay_s, ROUND(COALESCE(late_share, 0), 3),
    CASE
        WHEN skipped > 0.3 * passages THEN 'interrompu'
        WHEN skipped > 0 OR avg_delay_s > disrupted_s OR late_share > late_max THEN 'perturbe'
        WHEN avg_delay_s > slow_s THEN 'ralenti'
        ELSE 'normal'
    END,
    CASE
        WHEN skipped > 0.3 * passages THEN CONCAT(CAST(skipped AS STRING), ' arrêts non desservis sur ', CAST(passages AS STRING))
        WHEN skipped > 0 THEN CONCAT(CAST(skipped AS STRING), ' arrêt(s) non desservi(s)')
        WHEN avg_delay_s > disrupted_s THEN CONCAT('retard moyen ', CAST(CAST(avg_delay_s AS INT) AS STRING),
                                                   ' s (habituel à cette heure : < ', CAST(CAST(slow_s AS INT) AS STRING), ' s)')
        WHEN late_share > late_max THEN CONCAT(CAST(CAST(late_share * 100 AS INT) AS STRING), ' % des trains à +3 min')
        WHEN avg_delay_s > slow_s THEN CONCAT('retard moyen ', CAST(CAST(avg_delay_s AS INT) AS STRING),
                                              ' s (habituel à cette heure : < ', CAST(CAST(slow_s AS INT) AS STRING), ' s)')
        ELSE 'trafic normal'
    END
FROM line_eval;

-- Arrêts non desservis au moins deux fois en 5 minutes : station fermée ou portion interrompue.
INSERT INTO stop_alerts
SELECT
    line_ref, MAX(line_name), stop_id, MAX(stop_name),
    UNIX_TIMESTAMP(CAST(window_start AS STRING)) * 1000,
    UNIX_TIMESTAMP(CAST(window_end AS STRING)) * 1000,
    COUNT(*)
FROM TABLE(TUMBLE(TABLE passages, DESCRIPTOR(ts), INTERVAL '5' MINUTE))
WHERE status = 'skipped'
GROUP BY line_ref, stop_id, window_start, window_end
HAVING COUNT(*) >= 2;

END;
