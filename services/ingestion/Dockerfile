FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./

# Utilisateur non-root.
RUN useradd --create-home app && mkdir -p /state && chown -R app /app /state
USER app

# La commande (producer.py, sink_timescale.py, sink_mongo.py) est fournie par docker compose.
CMD ["python", "producer.py"]
