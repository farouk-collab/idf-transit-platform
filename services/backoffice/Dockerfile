FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN DJANGO_SECRET_KEY=build python manage.py collectstatic --noinput \
    && useradd --create-home app && chown -R app /app
USER app
EXPOSE 8000
ENTRYPOINT ["sh", "/app/entrypoint.sh"]
