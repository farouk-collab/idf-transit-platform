"""Assets Dagster du batch : GTFS IDFM, météo, référentiel du simulateur, archive Parquet du lac.

Dépendances :
    gtfs_zip ─┬─ ref_lines ─┬─ ref_timetable ── simulator_reference
              └─ ref_stops ─┘
    weather_hourly                (toutes les heures)
    passages_archive              (partition quotidienne : raw.passages → Parquet)
    modèles dbt                   (toutes les 15 min : staging → marts → jeu ML, avec tests)
"""
import io
import json
import os
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import psycopg2
import pyarrow as pa
import pyarrow.parquet as pq
import requests
from dagster import (
    AssetExecutionContext,
    DailyPartitionsDefinition,
    Definitions,
    MaterializeResult,
    MetadataValue,
    ScheduleDefinition,
    asset,
    build_schedule_from_partitioned_job,
    define_asset_job,
)

from . import gtfs, weather
from .dbt_assets import dbt_resource, idf_dbt_models

GTFS_URL = os.getenv("GTFS_URL", "https://eu.ftp.opendatasoft.com/stif/GTFS/IDFM-gtfs.zip")
DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
PG_DSN = os.getenv("PG_DSN", "postgresql://transit:transit@timescaledb:5432/transit")
SQL_DIR = Path(os.getenv("SQL_DIR", "/sql"))
PARIS = ZoneInfo("Europe/Paris")
TIMETABLE_DAYS = int(os.getenv("TIMETABLE_DAYS", "2"))  # aujourd'hui + lendemain
# Lignes du simulateur : métro, RER et trams (réseau structurant).
SIM_MODES = set(os.getenv("SIM_MODES", "metro,rail,tram").split(","))


# --- Accès base -------------------------------------------------------------------------------------
def pg():
    conn = psycopg2.connect(PG_DSN)
    with conn, conn.cursor() as cur:  # schéma idempotent : utile si la base existait avant l'étape E2
        cur.execute((SQL_DIR / "002_ref.sql").read_text(encoding="utf-8"))
    return conn


def copy_df(conn, table: str, df: pd.DataFrame) -> None:
    buf = io.StringIO()
    df.to_csv(buf, index=False, header=False, na_rep="\\N")
    buf.seek(0)
    with conn.cursor() as cur:
        cur.copy_expert(f"COPY {table} ({', '.join(df.columns)}) FROM STDIN WITH (FORMAT csv, NULL '\\N')", buf)


def gtfs_path() -> Path:
    return DATA_DIR / "gtfs" / "IDFM-gtfs.zip"


# --- GTFS -------------------------------------------------------------------------------------------
@asset(group_name="gtfs", description="Archive GTFS IDFM, retéléchargée seulement si elle a changé.")
def gtfs_zip(context: AssetExecutionContext) -> MaterializeResult:
    path = gtfs_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    headers = {}
    if path.exists():
        headers["If-Modified-Since"] = datetime.utcfromtimestamp(path.stat().st_mtime).strftime(
            "%a, %d %b %Y %H:%M:%S GMT")
    with requests.get(GTFS_URL, headers=headers, stream=True, timeout=120) as r:
        if r.status_code == 304:
            context.log.info("GTFS inchangé depuis le dernier téléchargement")
        else:
            r.raise_for_status()
            tmp = path.with_suffix(".part")
            with open(tmp, "wb") as f:
                for block in r.iter_content(1 << 20):
                    f.write(block)
            tmp.replace(path)
    with zipfile.ZipFile(path) as zf:
        files = zf.namelist()
    return MaterializeResult(metadata={"taille_mo": round(path.stat().st_size / 1e6, 1),
                                       "fichiers": MetadataValue.text(", ".join(sorted(files)))})


@asset(group_name="gtfs", deps=[gtfs_zip], description="Lignes tram / métro / RER-train / bus (ref.lines).")
def ref_lines() -> MaterializeResult:
    with zipfile.ZipFile(gtfs_path()) as zf:
        df = gtfs.lines(zf)
    with pg() as conn:
        conn.cursor().execute("TRUNCATE ref.lines")
        copy_df(conn, "ref.lines", df)
    return MaterializeResult(metadata={"lignes": len(df), "par_mode": MetadataValue.json(
        df["mode"].value_counts().to_dict())})


@asset(group_name="gtfs", deps=[gtfs_zip], description="Arrêts et zones d'arrêt (ref.stops).")
def ref_stops() -> MaterializeResult:
    with zipfile.ZipFile(gtfs_path()) as zf:
        df = gtfs.stops(zf)
    with pg() as conn:
        conn.cursor().execute("TRUNCATE ref.stops")
        copy_df(conn, "ref.stops", df)
    return MaterializeResult(metadata={"arrets": len(df)})


@asset(group_name="gtfs", deps=[ref_lines, ref_stops],
       description="Horaires théoriques du jour et du lendemain pour le réseau (ref.timetable).")
def ref_timetable(context: AssetExecutionContext) -> MaterializeResult:
    # Le lendemain est chargé d'avance : sinon, entre minuit et le passage du job (4 h 30),
    # la table ne contient aucun horaire pour la nouvelle date et l'appli ne trouve plus rien.
    today = datetime.now(PARIS).date()
    days = [today + timedelta(days=i) for i in range(TIMETABLE_DAYS)]
    rows, trips = {}, set()
    with pg() as conn:
        route_ids = {r[0] for r in _query(conn, "SELECT route_id FROM ref.lines")}
        cur = conn.cursor()
        # La veille reste utile après minuit (courses de nuit) ; au-delà, on purge.
        cur.execute("DELETE FROM ref.timetable WHERE service_date < %s", (today - timedelta(days=1),))
        with zipfile.ZipFile(gtfs_path()) as zf:
            for day in days:
                cur.execute("DELETE FROM ref.timetable WHERE service_date = %s", (day,))
                rows[day] = 0
                for chunk in gtfs.timetable_chunks(zf, day, route_ids):  # écrit au fil de l'eau
                    copy_df(conn, "ref.timetable", chunk)
                    rows[day] += len(chunk)
                    trips |= set(chunk["trip_id"])
                context.log.info(f"{rows[day]} horaires pour le {day}")
        cur.execute("ANALYZE ref.timetable")  # statistiques à jour après le chargement en masse
    return MaterializeResult(metadata={"dates": ", ".join(str(d) for d in days),
                                       "horaires": sum(rows.values()), "courses": len(trips)})


@asset(group_name="gtfs", deps=[ref_timetable],
       description="Parcours réels des lignes, utilisés par le simulateur à la place du référentiel codé en dur.")
def simulator_reference() -> MaterializeResult:
    day = datetime.now(PARIS).date()
    with pg() as conn:
        lines_df = pd.read_sql("SELECT * FROM ref.lines", conn)
        lines_df = lines_df[lines_df["mode"].isin(SIM_MODES)]  # pas de bus dans le simulateur
        tt = pd.read_sql("SELECT * FROM ref.timetable WHERE service_date = %(d)s AND route_id = ANY(%(r)s)",
                         conn, params={"d": day, "r": list(lines_df["route_id"])})
        stops_df = pd.read_sql("SELECT stop_id, name, lat, lon FROM ref.stops", conn)
    paths = gtfs.line_paths(tt[tt["route_id"].isin(lines_df["route_id"])], stops_df, lines_df)
    out = DATA_DIR / "reference" / "lines.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(paths, ensure_ascii=False, indent=1), encoding="utf-8")
    return MaterializeResult(metadata={"lignes": len(paths), "arrets": sum(len(p["stops"]) for p in paths),
                                       "fichier": str(out)})


# --- Météo ------------------------------------------------------------------------------------------
@asset(group_name="meteo", description="Météo horaire Open-Meteo (7 jours passés + 2 jours de prévision).")
def weather_hourly() -> MaterializeResult:
    df = weather.fetch()
    with pg() as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE TEMP TABLE w (LIKE raw.weather_hourly INCLUDING DEFAULTS) ON COMMIT DROP")
        copy_df(conn, "w", df)
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO raw.weather_hourly SELECT * FROM w
                ON CONFLICT (zone, time) DO UPDATE SET temperature_2m = EXCLUDED.temperature_2m,
                  precipitation = EXCLUDED.precipitation, snowfall = EXCLUDED.snowfall,
                  wind_speed_10m = EXCLUDED.wind_speed_10m, weather_code = EXCLUDED.weather_code
            """)
    return MaterializeResult(metadata={"lignes": len(df), "pluie_max_mm": float(df["precipitation"].max() or 0)})


# --- Lac de données ---------------------------------------------------------------------------------
daily = DailyPartitionsDefinition(start_date="2026-12-01", timezone="Europe/Paris")


@asset(group_name="lac", partitions_def=daily,
       description="Archive Parquet des passages d'une journée (lac partitionné par date, prêt pour HDFS / S3).")
def passages_archive(context: AssetExecutionContext) -> MaterializeResult:
    day = date.fromisoformat(context.partition_key)
    start = datetime.combine(day, datetime.min.time(), PARIS)
    with pg() as conn:
        df = pd.read_sql("SELECT * FROM raw.passages WHERE scheduled_time >= %(a)s AND scheduled_time < %(b)s",
                         conn, params={"a": start, "b": start + timedelta(days=1)})
    out = DATA_DIR / "lake" / "passages" / f"service_date={day}" / "part-0.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pandas(df, preserve_index=False), out, compression="zstd")
    return MaterializeResult(metadata={"passages": len(df), "fichier": str(out)})


# --- Export Power BI ---------------------------------------------------------------------------------
POWERBI_TABLES = ["dim_ligne", "fait_ponctualite_horaire", "fait_perturbation", "synthese_type_perturbation",
                  "qualite_detection", "etat_lignes_actuel"]


@asset(group_name="bi", deps=[idf_dbt_models],
       description="Modèle en étoile du schéma bi exporté en CSV (UTF-8, séparateur ;) et Parquet pour Power BI.")
def powerbi_export() -> MaterializeResult:
    out = DATA_DIR / "exports" / "powerbi"
    out.mkdir(parents=True, exist_ok=True)
    counts = {}
    with pg() as conn:
        for table in POWERBI_TABLES:
            df = pd.read_sql(f"SELECT * FROM bi.{table}", conn)
            # Excel / Power BI (Windows) lisent correctement l'UTF-8 avec BOM et le « ; » français.
            df.to_csv(out / f"{table}.csv", index=False, sep=";", encoding="utf-8-sig", decimal=",")
            pq.write_table(pa.Table.from_pandas(df, preserve_index=False), out / f"{table}.parquet")
            counts[table] = len(df)
    return MaterializeResult(metadata={"dossier": str(out), "lignes": MetadataValue.json(counts)})


def _query(conn, sql: str):
    with conn.cursor() as cur:
        cur.execute(sql)
        return cur.fetchall()


gtfs_job = define_asset_job("gtfs_quotidien", selection=[gtfs_zip, ref_lines, ref_stops, ref_timetable,
                                                          simulator_reference])
weather_job = define_asset_job("meteo_horaire", selection=[weather_hourly])
dbt_job = define_asset_job("dbt_transformations", selection=[idf_dbt_models])
powerbi_job = define_asset_job("export_powerbi", selection=[powerbi_export])
archive_job = define_asset_job("archive_quotidienne", selection=[passages_archive], partitions_def=daily)

defs = Definitions(
    assets=[gtfs_zip, ref_lines, ref_stops, ref_timetable, simulator_reference, weather_hourly, passages_archive,
            idf_dbt_models, powerbi_export],
    jobs=[gtfs_job, weather_job, archive_job, dbt_job, powerbi_job],
    resources={"dbt": dbt_resource},
    schedules=[
        ScheduleDefinition(job=gtfs_job, cron_schedule="30 4 * * *", execution_timezone="Europe/Paris"),
        ScheduleDefinition(job=weather_job, cron_schedule="5 * * * *", execution_timezone="Europe/Paris"),
        build_schedule_from_partitioned_job(archive_job, hour_of_day=2),
        ScheduleDefinition(job=dbt_job, cron_schedule="*/15 * * * *", execution_timezone="Europe/Paris"),
        ScheduleDefinition(job=powerbi_job, cron_schedule="30 6 * * *", execution_timezone="Europe/Paris"),
    ],
)
