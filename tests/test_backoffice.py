from datetime import datetime, timedelta, timezone

import pytest

from reseau.publication import build_payload, publish

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


def test_payload_for_future_works():
    p = build_payload("C01743", "travaux", "interrupted", "Pas de trains entre Gare du Nord et Châtelet",
                      NOW + timedelta(days=2), NOW + timedelta(days=2, hours=6), NOW)
    assert p["starts_in_min"] == 2 * 24 * 60 and p["duration_min"] == 360 and p["planned"]


def test_payload_already_started_counts_remaining_time():
    p = build_payload("C01742", "accident_personne", "interrupted", "Trafic interrompu",
                      NOW - timedelta(minutes=20), NOW + timedelta(minutes=40), NOW)
    assert p["starts_in_min"] == 0 and p["duration_min"] == 40 and not p["planned"]


def test_payload_rejects_inverted_dates():
    with pytest.raises(ValueError):
        build_payload("C01742", "greve", "reduced_service", "x", NOW, NOW - timedelta(hours=1), NOW)


def test_publish_logs_in_then_posts():
    calls = []

    class Resp:
        def __init__(self, body):
            self.body = body

        def raise_for_status(self):
            pass

        def json(self):
            return self.body

    class Session:
        def post(self, url, **kw):
            calls.append((url, kw))
            return Resp({"access_token": "t"} if url.endswith("/auth/token") else {"disruption_id": "OPS-1"})

    assert publish("http://api", "op", "pw", {"line_ref": "C01742"}, Session()) == "OPS-1"
    assert calls[1][1]["headers"]["Authorization"] == "Bearer t"


def test_k8s_schema_sql_matches_db_init():
    """Les scripts SQL copiés pour le Job de migration Kubernetes ne doivent pas diverger."""
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    for src in (root / "db" / "init").glob("*.sql"):
        copy = root / "deploy" / "k8s" / "base" / "sql" / src.name
        assert copy.read_text(encoding="utf-8") == src.read_text(encoding="utf-8"), src.name
