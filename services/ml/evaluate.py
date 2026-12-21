"""Métriques d'évaluation et prédictions de référence (pures, testées)."""
import numpy as np
import pandas as pd

from features import LATE_S


def baselines(test: pd.DataFrame, train: pd.DataFrame) -> dict[str, np.ndarray]:
    """Deux références honnêtes qu'un modèle utile doit battre :
    - persistance : le retard reste celui de l'arrêt précédent ;
    - moyenne historique de la ligne à cette heure (apprise sur le passé uniquement).
    """
    mean_lh = train.groupby(["line_ref", "hour_paris"])["target_delay_s"].mean()
    mean_line = train.groupby("line_ref")["target_delay_s"].mean()
    overall = train["target_delay_s"].mean()
    keys = list(zip(test["line_ref"], test["hour_paris"], strict=True))
    hist = np.array([mean_lh.get(k, mean_line.get(k[0], overall)) for k in keys], dtype=float)
    return {
        "persistance": test["prev_stop_delay_s"].astype(float).to_numpy(),
        "moyenne_ligne_heure": hist,
    }


def metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    err = y_pred - y_true
    late_true, late_pred = y_true > LATE_S, y_pred > LATE_S
    tp = float(np.sum(late_true & late_pred))
    return {
        "mae_s": float(np.mean(np.abs(err))),
        "rmse_s": float(np.sqrt(np.mean(err ** 2))),
        "median_ae_s": float(np.median(np.abs(err))),
        "late_precision": tp / max(1.0, float(np.sum(late_pred))),
        "late_recall": tp / max(1.0, float(np.sum(late_true))),
    }


def mae_by(df: pd.DataFrame, y_pred: np.ndarray, column: str) -> dict[str, float]:
    err = np.abs(np.asarray(y_pred, dtype=float) - df["target_delay_s"].to_numpy(dtype=float))
    return pd.Series(err, index=df.index).groupby(df[column]).mean().round(1).to_dict()
