import numpy as np
import pandas as pd

from evaluate import baselines, mae_by, metrics
from features import CATEGORICAL, FEATURES, prepare, temporal_split


def frame(n=400, seed=0):
    rng = np.random.default_rng(seed)
    prev = rng.normal(60, 40, n)
    df = pd.DataFrame({
        "event_id": [f"e{i}" for i in range(n)],
        "scheduled_time": pd.date_range("2026-12-21", periods=n, freq="min", tz="UTC"),
        "stop_index": rng.integers(1, 20, n), "prev_stop_delay_s": prev,
        "hour_paris": rng.integers(0, 24, n), "iso_dow": 1, "minutes_since_disruption_start": -1,
        "precipitation_mm": 0.0, "snowfall_cm": 0.0, "temperature_c": 5.0, "wind_kmh": 10.0,
        "line_recent_avg_delay_s": None, "line_recent_late_share": None, "line_recent_skipped": None,
        "is_rush": rng.random(n) > 0.5, "disruption_planned": False,
        "line_ref": rng.choice(["C01371", "C01384"], n), "mode": "metro",
        "disruption_category": rng.choice(["aucune", "travaux"], n), "disruption_effect": "aucun",
        "line_recent_state": "normal",
    })
    df["target_delay_s"] = prev + rng.normal(5, 10, n)
    return df


def test_prepare_types_and_unknown_categories():
    df = frame()
    x, cats = prepare(df)
    assert list(x.columns) == FEATURES
    assert all(isinstance(x[c].dtype, pd.CategoricalDtype) for c in CATEGORICAL)
    new = df.head(3).copy()
    new["line_ref"] = "C99999"  # ligne jamais vue : devient manquante, pas d'erreur
    x2, _ = prepare(new, cats)
    assert x2["line_ref"].isna().all()


def test_temporal_split_never_puts_future_in_train():
    train, test = temporal_split(frame())
    assert train["scheduled_time"].max() < test["scheduled_time"].min()
    assert 0.15 < len(test) / (len(train) + len(test)) < 0.25


def test_metrics_and_baselines():
    df = frame()
    train, test = temporal_split(df)
    refs = baselines(test, train)
    assert set(refs) == {"persistance", "moyenne_ligne_heure"}
    m = metrics(test["target_delay_s"], refs["persistance"])
    assert 0 < m["mae_s"] < 30  # la cible suit le retard précédent à ~5 s près
    assert metrics([0, 400], [0, 400])["late_recall"] == 1.0
    assert set(mae_by(test, refs["persistance"], "disruption_category")) <= {"aucune", "travaux"}


def test_model_beats_persistence_when_signal_exists():
    from sklearn.ensemble import HistGradientBoostingRegressor

    df = frame(3000, seed=1)
    train, test = temporal_split(df)
    x_tr, cats = prepare(train)
    x_te, _ = prepare(test, cats)
    resid = train["target_delay_s"] - train["prev_stop_delay_s"]
    est = HistGradientBoostingRegressor(categorical_features="from_dtype", max_iter=100).fit(x_tr, resid)
    model_mae = metrics(test["target_delay_s"], test["prev_stop_delay_s"] + est.predict(x_te))["mae_s"]
    assert model_mae < metrics(test["target_delay_s"], baselines(test, train)["persistance"])["mae_s"]
