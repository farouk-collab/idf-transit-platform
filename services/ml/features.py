"""Préparation des variables du modèle de retard (pure, testée).

Les données viennent de `ml.ml_delay_training` (dbt), où chaque variable est connue avant
l'heure prévue du passage. Ici on ne fait que typer et encoder.
"""
import pandas as pd

TARGET = "target_delay_s"
NUMERIC = [
    "stop_index", "prev_stop_delay_s", "hour_paris", "iso_dow", "minutes_since_disruption_start",
    "precipitation_mm", "snowfall_cm", "temperature_c", "wind_kmh",
    "line_recent_avg_delay_s", "line_recent_late_share", "line_recent_skipped",
]
BOOLEAN = ["is_rush", "disruption_planned"]
CATEGORICAL = ["line_ref", "mode", "disruption_category", "disruption_effect", "line_recent_state"]
FEATURES = NUMERIC + BOOLEAN + CATEGORICAL
LATE_S = 180

QUERY = f"SELECT event_id, scheduled_time, {TARGET}, {', '.join(FEATURES)} FROM ml.ml_delay_training"


def prepare(df: pd.DataFrame, categories: dict[str, list[str]] | None = None) -> tuple[pd.DataFrame, dict]:
    """Renvoie X (types prêts pour HistGradientBoosting) et les catégories connues.

    `categories` : celles vues à l'entraînement ; une valeur nouvelle au moment de prédire
    devient manquante au lieu de faire échouer le modèle.
    """
    x = pd.DataFrame(index=df.index)
    for col in NUMERIC:
        x[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
    for col in BOOLEAN:
        x[col] = df[col].fillna(False).astype(bool).astype("float64")
    learned = {} if categories is None else categories
    for col in CATEGORICAL:
        values = df[col].fillna("inconnu").astype(str)
        cats = learned.get(col) if categories is not None else sorted(values.unique())
        learned[col] = cats
        x[col] = pd.Categorical(values, categories=cats)
    return x[FEATURES], learned


def temporal_split(df: pd.DataFrame, test_share: float = 0.2) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Le passé pour apprendre, le futur pour évaluer : jamais de mélange aléatoire."""
    df = df.sort_values("scheduled_time")
    cut = df["scheduled_time"].quantile(1 - test_share)
    return df[df["scheduled_time"] < cut], df[df["scheduled_time"] >= cut]
