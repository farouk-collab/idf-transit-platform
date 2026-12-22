"""API IDF Transit : état du réseau, perturbations, ponctualité, prédiction de retard, flux live.

Lecture publique (cache Redis), écriture et prédiction protégées par JWT :
  - viewer   : POST /predict
  - operator : POST /disruptions (déclaration manuelle), POST /admin/model/reload
"""
import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import httpx
import redis.asyncio as redis
from aiokafka import AIOKafkaProducer
from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import BaseModel, Field

from app import modes
from app.cache import Cache
from app.config import settings
from app.live import LiveHub, kafka_to_hub
from app.ml import ModelHolder
from app.planner import Planner
from app.reliability import leg_reliability, option_reliability
from app.repository import Repository
from app.router import plan
from app.security import create_token, hash_password, require_role, verify_password

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
PARIS = ZoneInfo("Europe/Paris")
log = logging.getLogger("api")

CATEGORIES = Literal["travaux", "greve", "manifestation", "evenement", "accident_personne", "colis_suspect",
                     "panne_materiel", "signalisation", "intemperies", "incident_voyageur", "malaise_voyageur"]
EFFECTS = Literal["delay", "interrupted", "stations_closed", "reduced_service"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    repo = Repository(settings.pg_dsn)
    await repo.open()
    for username, (password, role) in settings.bootstrap_users.items():
        await repo.ensure_user(username, hash_password(password), role)
    redis_client = redis.from_url(settings.redis_url, decode_responses=True)
    producer = AIOKafkaProducer(bootstrap_servers=settings.kafka_bootstrap)
    try:
        await producer.start()
    except Exception as e:  # noqa: BLE001
        log.warning("Kafka indisponible pour la déclaration de perturbations : %s", e)
        producer = None
    model = ModelHolder(settings.mlflow_uri, settings.model_uri)
    hub = LiveHub()
    planner = Planner(repo)
    app.state.planner = planner
    tasks = [asyncio.create_task(planner.warm(datetime.now(PARIS).date())),
             asyncio.create_task(model.keep_loaded()),
             asyncio.create_task(kafka_to_hub(settings.kafka_bootstrap, settings.live_topics, hub, redis_client))]
    app.state.repo, app.state.cache, app.state.model, app.state.hub, app.state.producer = (
        repo, Cache(redis_client, settings.cache_ttl_s), model, hub, producer)
    yield
    for t in tasks:
        t.cancel()
    if producer:
        await producer.stop()
    await redis_client.aclose()
    await repo.close()


app = FastAPI(title="IDF Transit API", version="1.0.0", lifespan=lifespan,
              contact={"name": "Ayinde Farouk SALAMI", "url": "https://github.com/farouk-collab"},
              description="Données temps réel des transports d'Île-de-France : état des lignes, perturbations "
                          "(travaux, grèves, manifestations, accidents…), ponctualité et prédiction de retard.")
app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins),
                   allow_methods=["GET", "POST", "PUT", "OPTIONS"], allow_headers=["Authorization", "Content-Type"])
Instrumentator().instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)


def repo(request: Request) -> Repository:
    return request.app.state.repo


def cache(request: Request) -> Cache:
    return request.app.state.cache


# --- Santé et authentification -----------------------------------------------------------------------
@app.get("/health", tags=["système"])
async def health(request: Request):
    m = request.app.state.model
    c = request.app.state.cache
    return {"status": "ok", "model_loaded": m.model is not None, "model_run": m.version, "model_error": m.error,
            "live_clients": len(request.app.state.hub.clients), "cache_hits": c.hits, "cache_misses": c.misses}


@app.post("/auth/token", tags=["auth"])
async def login(form: OAuth2PasswordRequestForm = Depends(), r: Repository = Depends(repo)):
    user = await r.get_user(form.username)
    if not user or not verify_password(form.password, user["password_hash"]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "identifiants incorrects")
    return {"access_token": create_token(user["username"], user["role"]), "token_type": "bearer",
            "role": user["role"]}


# --- Réseau ------------------------------------------------------------------------------------------
@app.get("/lines", tags=["réseau"])
async def lines(mode: Literal["metro", "rail", "tram"] | None = None, r: Repository = Depends(repo),
                c: Cache = Depends(cache)):
    """Toutes les lignes structurantes avec leur état courant calculé par Flink."""
    return await c.get_or_set(Cache.key("lines", {"mode": mode}), lambda: r.lines(mode))


@app.get("/network", tags=["réseau"])
async def network(request: Request, c: Cache = Depends(cache)):
    """Tracé des lignes (arrêts ordonnés et coordonnées) issu du GTFS, pour la carte.
    Lu dans le fichier produit par Dagster ; mis en cache une heure."""
    async def load():
        path = Path(settings.reference_path)
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        colors = {row["line_ref"]: row.get("color") for row in await request.app.state.repo.lines(None)}
        return [{**line, "color": colors.get(line["line_ref"])} for line in data]
    return await c.get_or_set("api:network", load, ttl_s=3600)


@app.get("/lines/{line_ref}/status", tags=["réseau"])
async def line_status(line_ref: str, limit: int = Query(30, le=500), r: Repository = Depends(repo),
                      c: Cache = Depends(cache)):
    rows = await c.get_or_set(Cache.key(f"status/{line_ref}", {"limit": limit}),
                              lambda: r.line_status_history(line_ref, limit))
    if not rows:
        raise HTTPException(404, f"aucun état connu pour la ligne {line_ref}")
    return {"line_ref": line_ref, "current": rows[0], "history": rows}


@app.get("/lines/{line_ref}/punctuality", tags=["réseau"])
async def punctuality(line_ref: str, hours: int = Query(24, le=24 * 31), r: Repository = Depends(repo),
                      c: Cache = Depends(cache)):
    return await c.get_or_set(Cache.key(f"punct/{line_ref}", {"h": hours}), lambda: r.punctuality(line_ref, hours),
                              ttl_s=300)


@app.get("/stops", tags=["réseau"])
async def stops(q: str = Query(..., min_length=2), limit: int = Query(20, le=100), r: Repository = Depends(repo)):
    return await r.search_stops(q, limit)


@app.get("/stops/{stop_id}/departures", tags=["réseau"])
async def departures(stop_id: str, limit: int = Query(10, le=50), r: Repository = Depends(repo),
                     c: Cache = Depends(cache)):
    """Prochains départs théoriques (GTFS du jour)."""
    return await c.get_or_set(Cache.key(f"dep/{stop_id}", {"n": limit}), lambda: r.next_departures(stop_id, limit),
                              ttl_s=30)


# --- Perturbations -----------------------------------------------------------------------------------
GEOCODER = "https://data.geopf.fr/geocodage/search"   # Géoplateforme IGN (Base Adresse Nationale)
ACTIVE = ("walk", "bike")                             # tronçons sans véhicule


@app.get("/geocode", tags=["réseau"])
async def geocode(q: str = Query(..., min_length=3, max_length=200), c: Cache = Depends(cache)):
    """Adresses d'Île-de-France correspondant au texte (Base Adresse Nationale, via la Géoplateforme IGN)."""
    async def compute():
        async with httpx.AsyncClient(headers={"User-Agent": "idf-transit-platform/1.0 (demo project)"}) as client:
            res = await client.get(GEOCODER, params={"q": q, "limit": 8, "lat": 48.8566, "lon": 2.3522}, timeout=8)
            res.raise_for_status()
        out = []
        for f in res.json().get("features", []):
            props, (lon, lat) = f["properties"], f["geometry"]["coordinates"]
            if str(props.get("postcode", "")).startswith(("75", "77", "78", "91", "92", "93", "94", "95")):
                out.append({"label": props["label"], "lat": lat, "lon": lon, "type": props.get("type")})
        return out[:5]
    try:
        return await c.get_or_set(Cache.key("geo", {"q": q.strip().lower()}), compute, ttl_s=86400)
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail="service d'adresses indisponible") from e


def _coord(lat: float | None, lon: float | None) -> tuple[float, float] | None:
    if lat is None or lon is None:
        return None
    if not (48.0 <= lat <= 49.3 and 1.4 <= lon <= 3.6):
        raise HTTPException(status_code=422, detail="point hors d'Île-de-France")
    return (lat, lon)


@app.get("/journeys", tags=["réseau"])
async def journeys(request: Request,
                   origin: str = Query("", alias="from", description="station de départ, ou libellé du point"),
                   destination: str = Query("", alias="to", description="station d'arrivée, ou libellé du point"),
                   from_lat: float | None = None, from_lon: float | None = None,
                   to_lat: float | None = None, to_lon: float | None = None,
                   access: Literal["walk", "bike"] = "walk",
                   sort: Literal["rapide", "fiable"] = "rapide",
                   at: str | None = Query(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$", description="heure HH:MM"),
                   day: Literal["today", "tomorrow"] = "today",
                   arrive_by: bool = Query(False, description="`at` est l'heure d'arrivée au plus tard"),
                   r: Repository = Depends(repo), c: Cache = Depends(cache)):
    """Itinéraires sur les horaires GTFS : métro, RER, train, tram et bus, jusqu'à 3 correspondances, y
    compris à pied entre stations proches (Connection Scan Algorithm en mémoire).
    Départ et arrivée : une station (nom exact, voir /stops) ou un point (`from_lat`/`from_lon`, adresse
    ou position, voir /geocode) rejoint à pied, ou à vélo au départ avec `access=bike`.
    `at` et `day` fixent l'heure de départ, ou d'arrivée au plus tard avec `arrive_by` (défaut : partir maintenant).
    Chaque tronçon porte sa fiabilité historique à cette heure (dbt) et l'état en direct de sa ligne
    (Flink) ; `sort=fiable` classe par fiabilité actuelle plutôt que par heure d'arrivée."""
    a, b = _coord(from_lat, from_lon), _coord(to_lat, to_lon)
    if (a is None and len(origin.strip()) < 2) or (b is None and len(destination.strip()) < 2):
        raise HTTPException(status_code=422, detail="départ et arrivée requis (station ou coordonnées)")
    if a is None and b is None and origin.strip().lower() == destination.strip().lower():
        raise HTTPException(status_code=422, detail="départ et arrivée identiques")
    if arrive_by and not at:
        raise HTTPException(status_code=422, detail="`arrive_by` demande une heure `at`")
    now = datetime.now(PARIS)
    service_day = now.date() + timedelta(days=1 if day == "tomorrow" else 0)
    if at:
        hh, mm = map(int, at.split(":"))
        t0 = hh * 3600 + mm * 60
    else:
        t0 = now.hour * 3600 + now.minute * 60 if day == "today" else 5 * 3600

    async def compute():
        planner: Planner | None = getattr(request.app.state, "planner", None)
        net = await planner.network(service_day) if planner else None
        if net is None:  # réseau en mémoire indisponible : ancien calcul SQL (stations, maintenant)
            if a or b or arrive_by:
                raise HTTPException(status_code=503, detail="calcul d'itinéraires en cours de préparation")
            return await r.journeys(origin, destination, limit=5)
        o = net.point_place(*a, origin.strip() or "Départ", access) if a else origin
        d = net.point_place(*b, destination.strip() or "Arrivée", "walk") if b else destination
        found = await asyncio.to_thread(plan, net, o, d, t0, 5, arrive_by)
        options = [{"legs": legs} for legs in found]
        for option in options:
            for leg in option["legs"]:
                if leg.get("mode") not in ACTIVE:
                    leg["service_date"] = service_day
        return await r.expand_legs(options)

    key = {"o": origin, "d": destination, "a": a, "b": b, "m": access, "t": t0, "day": str(service_day), "ab": arrive_by}
    options = await c.get_or_set(Cache.key("journeys", key), compute, ttl_s=60)
    refs = [leg["line_ref"] for o in options for leg in o["legs"] if leg.get("line_ref")]
    rides = [leg for o in options[:1] for leg in o["legs"] if leg.get("mode") not in ACTIVE]
    hour = (rides[0]["departure_s"] // 3600) % 24 if rides else 0
    rel = await r.reliability(refs, hour) if refs else {}
    for option in options:
        legs = option["legs"]
        for leg in legs:
            if leg.get("mode") not in ACTIVE:
                leg["reliability"] = leg_reliability(rel.get(leg.get("line_ref")))
        option["departure_s"] = legs[0]["departure_s"]
        option["arrival_s"] = legs[-1]["arrival_s"]
        option["duration_min"] = round((option["arrival_s"] - option["departure_s"]) / 60)
        option["transfers"] = max(0, sum(1 for leg in legs if leg.get("mode") not in ACTIVE) - 1)
        option["walk_min"] = round(sum(leg.get("walk_s", 0) for leg in legs if leg.get("mode") == "walk") / 60)
        option["bike_min"] = round(sum(leg.get("walk_s", 0) for leg in legs if leg.get("mode") == "bike") / 60)
        option["reliability"] = option_reliability([leg for leg in legs if leg.get("mode") != "bike"])
    if sort == "fiable":
        options.sort(key=lambda o: (-(o["reliability"]["live_score"] or 0), o["arrival_s"]))
    return options


@app.get("/journeys/other", tags=["réseau"])
async def journeys_other(origin: str = Query("", alias="from"), destination: str = Query("", alias="to"),
                         from_lat: float | None = None, from_lon: float | None = None,
                         to_lat: float | None = None, to_lon: float | None = None,
                         r: Repository = Depends(repo), c: Cache = Depends(cache)):
    """Le même trajet à pied, à vélo et en voiture (routeur OSRM d'OpenStreetMap ; estimation sinon).
    Départ et arrivée : une station, ou un point donné par ses coordonnées."""
    a = _coord(from_lat, from_lon) or (await r.station_point(origin) if len(origin.strip()) >= 2 else None)
    b = _coord(to_lat, to_lon) or (await r.station_point(destination) if len(destination.strip()) >= 2 else None)
    if not a or not b:
        raise HTTPException(status_code=404, detail="station inconnue")
    hour = datetime.now(PARIS).hour

    async def compute():
        async with httpx.AsyncClient(headers={"User-Agent": "idf-transit-platform/1.0 (demo project)"}) as client:
            return [await modes.route(client, m, a, b, hour) for m in ("foot", "bike", "car")]
    return await c.get_or_set(Cache.key("other", {"a": a, "b": b, "h": hour}), compute, ttl_s=3600)


@app.get("/disruptions", tags=["perturbations"])
async def disruptions(status_: Literal["announced", "open", "closed"] | None = Query(None, alias="status"),
                      category: CATEGORIES | None = None, limit: int = Query(50, le=500),
                      r: Repository = Depends(repo), c: Cache = Depends(cache)):
    return await c.get_or_set(Cache.key("dis", {"s": status_, "c": category, "n": limit}),
                              lambda: r.disruptions(status_, category, limit))


@app.get("/disruptions/impact", tags=["perturbations"])
async def impact(r: Repository = Depends(repo), c: Cache = Depends(cache)):
    """Impact moyen par type de perturbation (dbt)."""
    return await c.get_or_set("api:impact", r.category_impact, ttl_s=300)


@app.get("/disruptions/detection", tags=["perturbations"])
async def detection(r: Repository = Depends(repo), c: Cache = Depends(cache)):
    """Qualité de la détection automatique par Flink : rappel, délai, fausses alertes."""
    return await c.get_or_set("api:detection", r.detection_summary, ttl_s=300)


class DisruptionIn(BaseModel):
    line_ref: str = Field(examples=["C01742"])
    category: CATEGORIES
    effect: EFFECTS
    message: str = Field(min_length=5, max_length=500)
    planned: bool = False
    starts_in_min: int = Field(0, ge=0, le=60 * 24 * 14)
    duration_min: int = Field(60, ge=5, le=60 * 24 * 7)


@app.post("/disruptions", status_code=201, tags=["perturbations"])
async def declare(body: DisruptionIn, request: Request, user: dict = Depends(require_role("operator")),
                  r: Repository = Depends(repo)):
    """Déclaration manuelle par un opérateur : publiée dans Kafka comme les autres perturbations."""
    producer = request.app.state.producer
    if producer is None:
        raise HTTPException(503, "Kafka indisponible")
    now = int(time.time() * 1000)
    start = now + body.starts_in_min * 60_000
    line_name = await r.line_name(body.line_ref)
    event = {
        "type": "disruption", "disruption_id": f"OPS-{body.line_ref}-{now}",
        "status": "announced" if body.starts_in_min > 0 else "open",
        "line_ref": body.line_ref, "line_name": line_name, "category": body.category, "cause": body.category,
        "planned": body.planned, "effect": body.effect, "severity": "major" if body.effect != "delay" else "minor",
        "service_ratio": None, "message": body.message, "stop_from": None, "stop_to": None,
        "announced_time": now, "start_time": start, "end_time": start + body.duration_min * 60_000,
        "event_time": now, "source": f"operateur:{user['sub']}",
    }
    await producer.send_and_wait("transit.disruptions", json.dumps(event).encode(), key=body.line_ref.encode())
    return event


# --- Prédiction ------------------------------------------------------------------------------------
class PredictIn(BaseModel):
    rows: list[dict] = Field(description="Lignes au format de ml.ml_delay_training (variables du modèle)")


@app.post("/predict", tags=["ML"])
async def predict(body: PredictIn, request: Request, _: dict = Depends(require_role("viewer"))):
    try:
        preds = request.app.state.model.predict(body.rows)
    except RuntimeError as e:
        raise HTTPException(503, str(e)) from e
    return {"model_run": request.app.state.model.version, "predicted_delay_s": preds}


@app.get("/predict/line/{line_ref}", tags=["ML"])
async def predict_line(line_ref: str, request: Request, limit: int = Query(5, le=50), r: Repository = Depends(repo),
                       _: dict = Depends(require_role("viewer"))):
    """Prédit le retard des derniers passages connus d'une ligne et le compare au retard réel."""
    rows = await r.latest_features(line_ref, limit)
    if not rows:
        raise HTTPException(404, f"pas de données ML pour {line_ref}")
    try:
        preds = request.app.state.model.predict(rows)
    except RuntimeError as e:
        raise HTTPException(503, str(e)) from e
    return [{"event_id": row["event_id"], "scheduled_time": row["scheduled_time"], "stop_index": row["stop_index"],
             "prev_stop_delay_s": row["prev_stop_delay_s"], "predicted_delay_s": p,
             "actual_delay_s": row["target_delay_s"], "disruption": row["disruption_category"]}
            for row, p in zip(rows, preds, strict=True)]


@app.post("/admin/model/reload", tags=["ML"])
async def reload_model(request: Request, _: dict = Depends(require_role("operator"))):
    await request.app.state.model.load()
    return {"model_run": request.app.state.model.version, "error": request.app.state.model.error}


# --- Temps réel ------------------------------------------------------------------------------------
@app.websocket("/ws/live")
async def live(ws: WebSocket, lines: str | None = None):
    """État des lignes, perturbations et alertes d'arrêt en direct. `?lines=C01742,C01371` pour filtrer."""
    hub = ws.app.state.hub
    await hub.connect(ws, set(lines.split(",")) if lines else None)
    try:
        while True:
            await ws.receive_text()  # garde la connexion ouverte (ping client)
    except WebSocketDisconnect:
        hub.disconnect(ws)
