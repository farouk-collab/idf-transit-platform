"""Entraînement du modèle de prédiction de retard, suivi et versionné dans MLflow.

1. lit `ml.ml_delay_training` (dbt) ;
2. coupe dans le temps : 80 % les plus anciens pour apprendre, 20 % les plus récents pour évaluer ;
3. apprend l'ÉCART au retard de l'arrêt précédent (la persistance est déjà très forte : le
   modèle doit expliquer ce qui s'y ajoute — perturbation, pointe, pluie, état de la ligne) ;
   la prédiction finale = retard précédent + écart prédit ;
4. compare honnêtement à deux références (persistance du retard, moyenne ligne × heure) ;
5. enregistre le modèle ; il ne devient « champion » (celui que sert l'API) que s'il bat la
   persistance ET le champion actuel sur le même jeu de test.
"""
import os
import time
import urllib.request

import mlflow
import mlflow.pyfunc
import numpy as np
import pandas as pd
from mlflow import MlflowClient
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sqlalchemy import create_engine

from evaluate import baselines, mae_by, metrics
from features import FEATURES, QUERY, TARGET, prepare, temporal_split
from model import DelayModel

TRACKING = os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
DSN = os.getenv("PG_SA_DSN", "postgresql+psycopg2://transit:transit@timescaledb:5432/transit")
MODEL_NAME = os.getenv("ML_MODEL_NAME", "idf-delay")
MIN_ROWS = int(os.getenv("ML_MIN_ROWS", "5000"))


def wait_for_mlflow(retries: int = 30) -> None:
    for _ in range(retries):
        try:
            urllib.request.urlopen(f"{TRACKING}/health", timeout=3)
            return
        except Exception:  # noqa: BLE001
            time.sleep(2)
    raise RuntimeError("MLflow injoignable")


def champion_mae(client: MlflowClient, test: pd.DataFrame) -> float | None:
    try:
        version = client.get_model_version_by_alias(MODEL_NAME, "champion")
    except Exception:  # noqa: BLE001 — pas encore de champion
        return None
    model = mlflow.pyfunc.load_model(f"models:/{MODEL_NAME}@champion")
    pred = model.predict(test[FEATURES])
    mae = metrics(test[TARGET].to_numpy(), pred)["mae_s"]
    print(f"[train] champion actuel v{version.version} : MAE {mae:.1f} s sur le même test", flush=True)
    return mae


def main() -> None:
    df = pd.read_sql(QUERY, create_engine(DSN))
    if len(df) < MIN_ROWS:
        raise SystemExit(f"[train] seulement {len(df)} lignes (< {MIN_ROWS}) : entraînement reporté")
    train, test = temporal_split(df)
    x_tr, categories = prepare(train)
    x_te, _ = prepare(test, categories)
    y_tr, y_te = train[TARGET].to_numpy(dtype=float), test[TARGET].to_numpy(dtype=float)

    wait_for_mlflow()
    mlflow.set_tracking_uri(TRACKING)
    mlflow.set_experiment("idf-delay")
    client = MlflowClient()

    with mlflow.start_run() as run:
        params = dict(max_iter=400, learning_rate=0.05, max_leaf_nodes=31, min_samples_leaf=40,
                      l2_regularization=1.0, loss="absolute_error", random_state=42)
        estimator = HistGradientBoostingRegressor(categorical_features="from_dtype", **params)
        prev_tr = train["prev_stop_delay_s"].to_numpy(dtype=float)
        prev_te = test["prev_stop_delay_s"].to_numpy(dtype=float)
        estimator.fit(x_tr, y_tr - prev_tr)
        pred = prev_te + estimator.predict(x_te)

        mlflow.log_params({**params, "rows_train": len(train), "rows_test": len(test), "target": "ecart_au_retard_precedent",
                           "test_from": str(test["scheduled_time"].min()), "features": len(FEATURES)})
        model_m = metrics(y_te, pred)
        mlflow.log_metrics({f"model_{k}": v for k, v in model_m.items()})
        refs = {name: metrics(y_te, p) for name, p in baselines(test, train).items()}
        for name, m in refs.items():
            mlflow.log_metrics({f"{name}_{k}": v for k, v in m.items()})
        gain = 1 - model_m["mae_s"] / refs["persistance"]["mae_s"]
        mlflow.log_metric("gain_vs_persistance", gain)

        # Où le modèle se trompe-t-il ? Par type de perturbation et par mode.
        mlflow.log_dict({"par_perturbation": mae_by(test, pred, "disruption_category"),
                         "par_mode": mae_by(test, pred, "mode")}, "erreur_par_segment.json")
        sample = x_te.sample(min(5000, len(x_te)), random_state=0)
        idx = x_te.index.get_indexer(sample.index)
        imp = permutation_importance(estimator, sample, (y_te - prev_te)[idx],
                                     scoring="neg_mean_absolute_error", n_repeats=3, random_state=0)
        mlflow.log_dict(dict(sorted(zip(FEATURES, np.round(imp.importances_mean, 2).tolist(), strict=True),
                                    key=lambda kv: -kv[1])), "importance_variables.json")

        info = mlflow.pyfunc.log_model("model", python_model=DelayModel(estimator, categories),
                                       code_paths=["features.py", "model.py"],
                                       input_example=test[FEATURES].head(3),
                                       registered_model_name=MODEL_NAME)
        version = info.registered_model_version
        print(f"[train] modèle v{version} : MAE {model_m['mae_s']:.1f} s | persistance "
              f"{refs['persistance']['mae_s']:.1f} s | moyenne ligne×heure {refs['moyenne_ligne_heure']['mae_s']:.1f} s"
              f" | gain {gain:+.1%}", flush=True)

        current = champion_mae(client, test)
        beats_baseline = model_m["mae_s"] < refs["persistance"]["mae_s"]
        beats_champion = current is None or model_m["mae_s"] < current
        promoted = beats_baseline and beats_champion
        mlflow.set_tag("promu_champion", str(promoted))
        if promoted:
            client.set_registered_model_alias(MODEL_NAME, "champion", version)
            print(f"[train] v{version} devient champion", flush=True)
        else:
            print(f"[train] v{version} non promu (bat la persistance : {beats_baseline}, "
                  f"bat le champion : {beats_champion})", flush=True)
        print(f"[train] run MLflow {run.info.run_id}", flush=True)


if __name__ == "__main__":
    main()
