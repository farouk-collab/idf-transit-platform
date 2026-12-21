#!/bin/bash
# Airflow de développement : SQLite + SequentialExecutor, webserver et scheduler dans un conteneur.
set -e
airflow db migrate
airflow users create --username admin --password admin --firstname Admin --lastname IDF \
  --role Admin --email admin@example.org 2>/dev/null || true
airflow scheduler &
exec airflow webserver --port 8080
