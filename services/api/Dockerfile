FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Le modèle MLflow embarque features.py / model.py (code_paths) : rien d'autre à copier.
COPY app ./app
RUN useradd --create-home app && chown -R app /app
USER app
ENV GIT_PYTHON_REFRESH=quiet
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
