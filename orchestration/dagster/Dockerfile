FROM python:3.12-slim

ENV DAGSTER_HOME=/opt/dagster/home
WORKDIR /opt/dagster/app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY idf_pipelines ./idf_pipelines
COPY workspace.yaml .
RUN mkdir -p $DAGSTER_HOME /data
COPY dagster.yaml $DAGSTER_HOME/

EXPOSE 3000
CMD ["dagster-webserver", "-h", "0.0.0.0", "-p", "3000", "-w", "workspace.yaml"]
