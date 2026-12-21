"""Modèle servi : prétraitement + régression, emballés ensemble pour MLflow (pyfunc).

L'API (E6) n'a qu'à envoyer les colonnes brutes de `ml.ml_delay_training` ; les catégories
apprises voyagent avec le modèle.
"""
import mlflow.pyfunc
import pandas as pd

from features import prepare


class DelayModel(mlflow.pyfunc.PythonModel):
    def __init__(self, estimator, categories: dict[str, list[str]]):
        self.estimator = estimator
        self.categories = categories

    # Pas d'annotation de type ici : MLflow 2.17 en déduirait une signature « liste » incompatible
    # avec un DataFrame ; la signature est tirée de l'exemple d'entrée.
    def predict(self, context, model_input, params=None):  # noqa: ARG002
        frame = pd.DataFrame(model_input)
        x, _ = prepare(frame, self.categories)
        # Le modèle prédit l'écart au retard de l'arrêt précédent (voir train.py).
        return frame["prev_stop_delay_s"].astype(float).to_numpy() + self.estimator.predict(x)
