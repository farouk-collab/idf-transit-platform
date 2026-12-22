import asyncio

import pytest
from fastapi.testclient import TestClient

from app.cache import Cache
from app.live import LiveHub
from app.main import app
from app.security import create_token, decode_token, hash_password


class FakeRepo:
    def __init__(self):
        self.calls = 0
        self.users = {"op": {"username": "op", "password_hash": hash_password("pw"), "role": "operator"},
                      "vi": {"username": "vi", "password_hash": hash_password("pw"), "role": "viewer"}}

    async def get_user(self, u):
        return self.users.get(u)

    async def lines(self, mode):
        self.calls += 1
        return [{"line_ref": "C01742", "short_name": "A", "mode": "rail", "state": "perturbe"}]

    async def line_status_history(self, line_ref, limit):
        return [] if line_ref == "INCONNUE" else [{"state": "normal", "window_end": "2026-12-21T10:00:00Z"}]

    async def line_name(self, line_ref):
        return {"C01742": "RER A"}.get(line_ref, line_ref)

    async def journeys(self, origin, destination, limit=3):
        leg = lambda dep, arr: {"line_ref": "C01384", "short_name": "14", "departure_s": dep, "arrival_s": arr,
                                "stops": [{"name": origin}, {"name": destination}]}
        return [{"legs": [leg(72000, 72480)]}, {"legs": [leg(72060, 72300), leg(72600, 73200)]}]

    async def reliability(self, line_refs, hour):
        return {"C01384": {"passages": 400, "on_time_rate": 0.9, "service_rate": 1.0, "avg_delay_s": 60,
                           "state": "ralenti", "reason": "retard", "open_disruptions": 0, "categories": None}}

    async def station_point(self, name):
        return {"Gare de Lyon": (48.844, 2.374), "Saint-Lazare": (48.876, 2.325)}.get(name)

    async def latest_features(self, line_ref, limit):
        return [{"event_id": "e1", "scheduled_time": "t", "stop_index": 3, "prev_stop_delay_s": 60,
                 "target_delay_s": 75, "disruption_category": "aucune"}]


class FakeRedis:
    def __init__(self):
        self.store = {}

    async def get(self, k):
        return self.store.get(k)

    async def set(self, k, v, ex=None):
        self.store[k] = v


class FakeModel:
    version = "run-1"
    error = None
    model = object()

    def predict(self, rows):
        return [r["prev_stop_delay_s"] + 10.0 for r in rows]


class FakeProducer:
    def __init__(self):
        self.sent = []

    async def send_and_wait(self, topic, value, key=None):
        self.sent.append((topic, value, key))


@pytest.fixture
def client():
    app.state.repo = FakeRepo()
    app.state.cache = Cache(FakeRedis(), 15)
    app.state.model = FakeModel()
    app.state.hub = LiveHub()
    app.state.producer = FakeProducer()
    return TestClient(app)  # sans « with » : pas de lifespan, donc ni base ni Kafka


def token(role):
    return {"Authorization": f"Bearer {create_token('x', role)}"}


def test_health(client):
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["model_loaded"]


def test_lines_are_cached(client):
    assert client.get("/lines").json()[0]["state"] == "perturbe"
    client.get("/lines")
    assert app.state.repo.calls == 1 and app.state.cache.hits == 1


def test_unknown_line_404(client):
    assert client.get("/lines/INCONNUE/status").status_code == 404


def test_login_and_roles(client):
    assert client.post("/auth/token", data={"username": "op", "password": "faux"}).status_code == 401
    tok = client.post("/auth/token", data={"username": "vi", "password": "pw"}).json()
    assert decode_token(tok["access_token"])["role"] == "viewer"


def test_declare_disruption_requires_operator(client):
    body = {"line_ref": "C01742", "category": "greve", "effect": "reduced_service",
            "message": "Mouvement social : 1 train sur 2", "planned": True, "starts_in_min": 120}
    assert client.post("/disruptions", json=body).status_code == 401
    assert client.post("/disruptions", json=body, headers=token("viewer")).status_code == 403
    r = client.post("/disruptions", json=body, headers=token("operator"))
    assert r.status_code == 201 and r.json()["status"] == "announced" and r.json()["line_name"] == "RER A"
    assert app.state.producer.sent[0][0] == "transit.disruptions"


def test_declare_rejects_unknown_category(client):
    body = {"line_ref": "C01742", "category": "invasion", "effect": "delay", "message": "texte assez long"}
    assert client.post("/disruptions", json=body, headers=token("operator")).status_code == 422


def test_predict(client):
    assert client.post("/predict", json={"rows": [{"prev_stop_delay_s": 30}]}).status_code == 401
    r = client.post("/predict", json={"rows": [{"prev_stop_delay_s": 30}]}, headers=token("viewer"))
    assert r.json()["predicted_delay_s"] == [40.0]
    line = client.get("/predict/line/C01742", headers=token("viewer")).json()
    assert line[0]["predicted_delay_s"] == 70.0 and line[0]["actual_delay_s"] == 75


def test_expired_token_rejected(client):
    old = create_token("x", "viewer", ttl_min=-1)
    assert client.post("/predict", json={"rows": []}, headers={"Authorization": f"Bearer {old}"}).status_code == 401


def test_live_hub_filters_by_line():
    class WS:
        def __init__(self):
            self.got = []

        async def accept(self):
            pass

        async def send_json(self, m):
            self.got.append(m)

    async def scenario():
        hub, a, b = LiveHub(), WS(), WS()
        await hub.connect(a, {"C01742"})
        await hub.connect(b, None)
        await hub.broadcast({"type": "line_status", "data": {"line_ref": "C01371"}})
        await hub.broadcast({"type": "line_status", "data": {"line_ref": "C01742"}})
        return a.got, b.got

    a_got, b_got = asyncio.run(scenario())
    assert len(a_got) == 1 and len(b_got) == 2


def test_cache_key_is_stable():
    assert Cache.key("x", {"b": 2, "a": 1, "c": None}) == "api:x?a=1&b=2"


def test_journeys_summary(client):
    options = client.get("/journeys", params={"from": "Gare de Lyon", "to": "Saint-Lazare"}).json()
    assert [o["duration_min"] for o in options] == [8, 19]
    assert [o["transfers"] for o in options] == [0, 1]
    assert options[1]["departure_s"] == 72060 and options[1]["arrival_s"] == 73200


def test_journeys_rejects_same_station(client):
    assert client.get("/journeys", params={"from": "Nation", "to": "nation"}).status_code == 422


def test_journeys_carry_reliability_and_can_sort_by_it(client):
    options = client.get("/journeys", params={"from": "Gare de Lyon", "to": "Saint-Lazare"}).json()
    rel = options[0]["reliability"]
    assert rel["score"] == 0.9 and rel["disrupted_now"] is True and rel["expected_delay_s"] == 60
    assert options[1]["reliability"]["score"] == 0.81  # deux tronçons : 0,9 × 0,9
    fiable = client.get("/journeys", params={"from": "Gare de Lyon", "to": "Saint-Lazare", "sort": "fiable"}).json()
    assert fiable[0]["reliability"]["live_score"] >= fiable[1]["reliability"]["live_score"]


def test_other_modes_fall_back_to_estimates(client, monkeypatch):
    import app.modes as m
    monkeypatch.setattr(m, "OSRM", {k: "http://127.0.0.1:9/indisponible" for k in m.OSRM})
    res = client.get("/journeys/other", params={"from": "Gare de Lyon", "to": "Saint-Lazare"}).json()
    assert [x["mode"] for x in res] == ["foot", "bike", "car"]
    assert all(x["source"] == "estimation" for x in res)
    assert res[0]["duration_min"] > res[1]["duration_min"]  # à pied plus lent qu'à vélo
    assert client.get("/journeys/other", params={"from": "Nulle Part", "to": "Saint-Lazare"}).status_code == 404



def test_journeys_departure_time_is_validated(client):
    assert client.get("/journeys", params={"from": "Gare de Lyon", "to": "Saint-Lazare", "at": "25:00"}).status_code == 422
    ok = client.get("/journeys", params={"from": "Gare de Lyon", "to": "Saint-Lazare", "at": "08:30", "day": "tomorrow"})
    assert ok.status_code == 200 and ok.json()[0]["transfers"] == 0


def test_journeys_validates_points_and_arrive_by(client):
    assert client.get("/journeys", params={"from": "Nation"}).status_code == 422             # arrivée manquante
    assert client.get("/journeys", params={"from_lat": 45.76, "from_lon": 4.83, "to": "Nation"}).status_code == 422  # Lyon
    assert client.get("/journeys", params={"from": "A", "to": "B", "arrive_by": True}).status_code == 422  # heure manquante
