"""Back-office Django : référentiel du réseau, journal des perturbations, annonces planifiées."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-change-me")
DEBUG = os.getenv("DJANGO_DEBUG", "false") == "true"
ALLOWED_HOSTS = os.getenv("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
CSRF_TRUSTED_ORIGINS = os.getenv("DJANGO_CSRF_ORIGINS", "http://127.0.0.1:8050,http://localhost:8050").split(",")

INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions",
    "django.contrib.messages", "django.contrib.staticfiles", "reseau",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware", "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware", "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware", "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware", "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "backoffice.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [BASE_DIR / "templates"], "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request", "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
WSGI_APPLICATION = "backoffice.wsgi.application"

# Même base que la plateforme : les tables Django vivent dans le schéma « backoffice »,
# le référentiel (ref.*) et le journal (staging.*) sont lus via des modèles non gérés.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": os.getenv("PG_HOST", "timescaledb"), "PORT": os.getenv("PG_PORT", "5432"),
        "NAME": os.getenv("PG_DB", "transit"), "USER": os.getenv("PG_USER", "transit"),
        "PASSWORD": os.getenv("PG_PASSWORD", "transit"),
        "OPTIONS": {"options": "-c search_path=backoffice,public"},
    }
}

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Publication vers le réseau : via l'API (compte au rôle « operator »).
API_URL = os.getenv("API_URL", "http://api:8000")
API_OPERATOR_USER = os.getenv("API_OPERATOR_USER", "operateur")
API_OPERATOR_PASSWORD = os.getenv("API_OPERATOR_PASSWORD", "operateur")

# Derrière Nginx en HTTPS (E10) : cookies sécurisés, HSTS, redirection. Désactivé en local (HTTP).
if os.getenv("DJANGO_SECURE", "false") == "true":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 31_536_000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
