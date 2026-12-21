"""Modèle champion MLflow, chargé en tâche de fond (le démarrage de l'API n'attend pas MLflow)."""
import asyncio
import logging

import pandas as pd

log = logging.getLogger("api.ml")


class ModelHolder:
    def __init__(self, tracking_uri: str, model_uri: str):
        self.tracking_uri = tracking_uri
        self.model_uri = model_uri
        self.model = None
        self.version: str | None = None
        self.error: str | None = None

    async def load(self) -> None:
        def _load():
            import mlflow
            mlflow.set_tracking_uri(self.tracking_uri)
            model = mlflow.pyfunc.load_model(self.model_uri)
            return model, model.metadata.run_id
        try:
            self.model, self.version = await asyncio.to_thread(_load)
            self.error = None
            log.info("modèle chargé : %s (run %s)", self.model_uri, self.version)
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            log.warning("modèle indisponible : %s", e)

    async def keep_loaded(self, retry_s: int = 60, refresh_s: int = 600) -> None:
        """Charge le modèle dès que MLflow répond, puis recharge périodiquement : un nouveau
        champion promu par Airflow est servi sans redémarrer l'API. MLflow absent (profil « ml »
        non démarré) : l'API fonctionne, seule la prédiction renvoie 503."""
        while True:
            await self.load()
            await asyncio.sleep(refresh_s if self.model is not None else retry_s)

    def predict(self, rows: list[dict]) -> list[float]:
        if self.model is None:
            raise RuntimeError(self.error or "modèle pas encore chargé")
        return [round(float(v), 1) for v in self.model.predict(pd.DataFrame(rows))]
