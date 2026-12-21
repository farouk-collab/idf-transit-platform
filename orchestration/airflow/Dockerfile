FROM apache/airflow:2.10.4-python3.12
# Fournisseur Docker : l'entraînement tourne dans l'image ml-train (dépendances isolées d'Airflow).
RUN pip install --no-cache-dir apache-airflow-providers-docker==3.14.1
