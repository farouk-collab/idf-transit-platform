"""Configuration par variables d'environnement (valeurs par défaut = développement local)."""
import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    pg_dsn: str = os.getenv("PG_DSN", "postgresql://transit:transit@timescaledb:5432/transit")
    redis_url: str = os.getenv("REDIS_URL", "redis://redis:6379/0")
    kafka_bootstrap: str = os.getenv("KAFKA_BOOTSTRAP", "kafka:9092")
    mlflow_uri: str = os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
    model_uri: str = os.getenv("MODEL_URI", "models:/idf-delay@champion")
    # Secret JWT : à fournir en production (Kubernetes Secret) ; valeur de dev sinon.
    jwt_secret: str = os.getenv("JWT_SECRET", "dev-secret-change-me")
    jwt_ttl_min: int = int(os.getenv("JWT_TTL_MIN", "60"))
    # Comptes créés au démarrage s'ils n'existent pas (développement).
    bootstrap_users: dict = field(default_factory=lambda: {
        "operateur": (os.getenv("API_OPERATOR_PASSWORD", "operateur"), "operator"),
        "lecteur": (os.getenv("API_VIEWER_PASSWORD", "lecteur"), "viewer"),
    })
    # Origines autorisées (CORS) : « * » en développement, liste explicite derrière Nginx.
    cors_origins: tuple = tuple(o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip())
    reference_path: str = os.getenv("REFERENCE_PATH", "/data/reference/lines.json")
    cache_ttl_s: int = int(os.getenv("CACHE_TTL_S", "15"))
    live_topics: tuple = ("transit.line_status", "transit.disruptions", "transit.stop_alerts")


settings = Settings()
