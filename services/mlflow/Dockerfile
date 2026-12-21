FROM python:3.12-slim
# SQLAlchemy < 2.0.36 : MLflow 2.17 importe FallbackAsyncAdaptedQueuePool, retiré ensuite.
RUN pip install --no-cache-dir mlflow==2.17.2 psycopg2-binary==2.9.10 "SQLAlchemy==2.0.35"
COPY entrypoint.sh /entrypoint.sh
EXPOSE 5000
ENTRYPOINT ["sh", "/entrypoint.sh"]
