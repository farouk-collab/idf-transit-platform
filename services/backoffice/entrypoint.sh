#!/bin/sh
set -e
python manage.py migrate --noinput
# Compte administrateur de développement (ignoré s'il existe déjà).
python manage.py createsuperuser --noinput 2>/dev/null || true
exec gunicorn backoffice.wsgi:application --bind 0.0.0.0:8000 --workers 2 --access-logfile -
