# Contexte de build : racine du dépôt (le projet dbt est embarqué pour dagster-dbt).
FROM python:3.12-slim

ENV DAGSTER_HOME=/opt/dagster/home \
    DBT_PROJECT_DIR=/opt/dagster/dbt \
    DBT_PROFILES_DIR=/opt/dagster/dbt
WORKDIR /opt/dagster/app
COPY orchestration/dagster/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY transform/dbt /opt/dagster/dbt
# Le manifeste dbt décrit les modèles : Dagster en fait des assets (lignage complet dans l'UI).
RUN cd /opt/dagster/dbt && rm -rf target && dbt parse --quiet

COPY orchestration/dagster/idf_pipelines ./idf_pipelines
COPY orchestration/dagster/workspace.yaml .
RUN mkdir -p $DAGSTER_HOME /data
COPY orchestration/dagster/dagster.yaml $DAGSTER_HOME/

EXPOSE 3000
CMD ["dagster-webserver", "-h", "0.0.0.0", "-p", "3000", "-w", "workspace.yaml"]
