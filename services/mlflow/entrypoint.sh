#!/bin/sh
# Crée la base « mlflow » si besoin (la base TimescaleDB peut exister d'avant cette étape), puis démarre.
python - <<'PY'
import os, time, psycopg2
for _ in range(30):
    try:
        conn = psycopg2.connect(os.environ["ADMIN_DSN"]); break
    except Exception:
        time.sleep(2)
conn.autocommit = True
cur = conn.cursor()
cur.execute("SELECT 1 FROM pg_database WHERE datname = 'mlflow'")
if not cur.fetchone():
    cur.execute("CREATE DATABASE mlflow")
    print("base mlflow créée")
PY
exec mlflow server --host 0.0.0.0 --port 5000 \
  --backend-store-uri "$BACKEND_URI" \
  --artifacts-destination /mlflow/artifacts --serve-artifacts
