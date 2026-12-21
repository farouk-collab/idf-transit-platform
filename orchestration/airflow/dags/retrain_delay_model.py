"""Réentraînement hebdomadaire du modèle de retard.

Dagster s'occupe des données (GTFS, météo, dbt toutes les 15 min) ; Airflow s'occupe du cycle
de vie du modèle. Le DAG :
  1. vérifie que le jeu d'entraînement dbt est assez gros et récent ;
  2. lance l'entraînement dans son propre conteneur (image ml-train, dépendances isolées) ;
     le script ne promeut le modèle « champion » que s'il bat la persistance ET l'ancien champion.
"""
from datetime import datetime, timedelta

import psycopg2
from airflow import DAG
from airflow.exceptions import AirflowSkipException
from airflow.operators.python import PythonOperator
from airflow.providers.docker.operators.docker import DockerOperator

PG_DSN = "postgresql://transit:transit@timescaledb:5432/transit"
MIN_ROWS = 5000
MAX_AGE_H = 6


def check_training_data() -> None:
    with psycopg2.connect(PG_DSN) as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*), extract(epoch FROM now() - max(scheduled_time)) / 3600 "
                    "FROM ml.ml_delay_training")
        rows, age_h = cur.fetchone()
    print(f"jeu d'entraînement : {rows} lignes, dernière donnée il y a {age_h or 0:.1f} h")
    if rows < MIN_ROWS:
        raise AirflowSkipException(f"pas assez de données ({rows} < {MIN_ROWS})")
    if age_h is not None and age_h > MAX_AGE_H:
        raise AirflowSkipException(f"données trop anciennes ({age_h:.1f} h) : dbt ou l'ingestion sont-ils arrêtés ?")


with DAG(
    dag_id="retrain_delay_model",
    description="Réentraîne et évalue le modèle de prédiction de retard (MLflow)",
    start_date=datetime(2026, 12, 1),
    schedule="0 3 * * 1",  # lundi 3 h
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=10)},
    tags=["ml", "mlflow"],
) as dag:
    check = PythonOperator(task_id="verifier_donnees", python_callable=check_training_data)

    train = DockerOperator(
        task_id="entrainer_et_evaluer",
        image="idf-transit-ml-train",
        network_mode="idf-transit_default",
        environment={
            "MLFLOW_TRACKING_URI": "http://mlflow:5000",
            "PG_SA_DSN": "postgresql+psycopg2://transit:transit@timescaledb:5432/transit",
            "GIT_PYTHON_REFRESH": "quiet",
        },
        docker_url="unix://var/run/docker.sock",
        auto_remove="success",
        mount_tmp_dir=False,
    )

    check >> train
