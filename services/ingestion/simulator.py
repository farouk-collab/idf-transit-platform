"""Simulateur de passages temps réel sur le réseau IDF.

Sert de source quand aucun jeton PRIM n'est configuré, et de jeu de données reproductible
pour les tests et pour le modèle ML. Il reproduit ce qui fait réellement varier le trafic :

- heures de pointe (7h-10h, 17h-20h) : passages plus fréquents, plus de retard ;
- retard qui s'accumule le long d'une course (bruit, charge, pluie) ;
- **perturbations typées**, chacune avec un effet différent sur le service (voir CATEGORIES) :
  travaux, grève, manifestation, accident de personne, colis suspect, panne, signalisation,
  intempéries, affluence liée à un événement, incident ou malaise voyageur.

Les perturbations **prévues** (travaux, grève, manifestation, événement) sont d'abord
*annoncées*, puis *ouvertes* à leur début, puis *closes* ; les imprévues s'ouvrent directement.

Tous les horodatages sont en millisecondes depuis l'epoch (UTC).
"""
import random
from dataclasses import asdict, dataclass, field

from reference import LINES, LINES_BY_REF, Line

RUSH_HOURS = ((7, 10), (17, 20))
MIN = 60

# Effets possibles sur le service :
#   delay           : les courses sont ralenties sur la portion touchée ;
#   interrupted     : plus aucun arrêt desservi sur la portion (passages « skipped »), retard au-delà ;
#   stations_closed : les trains passent sans s'arrêter aux stations fermées ;
#   reduced_service : moins de trains sur toute la ligne (une partie des départs supprimée).
CATEGORIES: dict[str, dict] = {
    # --- prévues (annoncées à l'avance) ---
    "travaux": dict(label="Travaux", planned=True, effect="interrupted", severity="major", scope=(2, 4),
                    duration=(180 * MIN, 360 * MIN), lead=(2 * 60 * MIN, 24 * 60 * MIN), extra=(240, 600),
                    text="trafic interrompu entre {a} et {b}, bus de remplacement mis en place"),
    "greve": dict(label="Mouvement social", planned=True, effect="reduced_service", severity="major", scope=None,
                  duration=(240 * MIN, 600 * MIN), lead=(6 * 60 * MIN, 48 * 60 * MIN), extra=(60, 240),
                  ratio=(0.33, 0.66), text="trafic réduit, environ {pct} % des trains assurés"),
    "manifestation": dict(label="Manifestation", planned=True, effect="stations_closed", severity="minor",
                          scope=(1, 2), duration=(120 * MIN, 300 * MIN), lead=(60 * MIN, 12 * 60 * MIN),
                          extra=(30, 120), text="station(s) fermée(s) entre {a} et {b} sur demande de la préfecture"),
    "evenement": dict(label="Affluence (événement)", planned=True, effect="delay", severity="minor", scope=(1, 2),
                      duration=(90 * MIN, 180 * MIN), lead=(60 * MIN, 24 * 60 * MIN), extra=(45, 150),
                      text="forte affluence attendue autour de {a}, trafic ralenti"),
    # --- imprévues ---
    "accident_personne": dict(label="Accident de personne", planned=False, effect="interrupted", severity="major",
                              scope=(1, 3), duration=(45 * MIN, 120 * MIN), extra=(300, 900),
                              text="trafic interrompu entre {a} et {b} suite à un accident de personne"),
    "colis_suspect": dict(label="Bagage abandonné", planned=False, effect="interrupted", severity="major",
                          scope=(1, 2), duration=(20 * MIN, 60 * MIN), extra=(180, 600),
                          text="trafic interrompu entre {a} et {b}, intervention des équipes de sécurité"),
    "panne_materiel": dict(label="Panne de matériel", planned=False, effect="delay", severity="major", scope=(1, 3),
                           duration=(20 * MIN, 60 * MIN), extra=(120, 420), text="train en panne vers {a}"),
    "signalisation": dict(label="Incident de signalisation", planned=False, effect="delay", severity="major",
                          scope=(2, 4), duration=(30 * MIN, 90 * MIN), extra=(120, 480),
                          text="incident de signalisation entre {a} et {b}"),
    "intemperies": dict(label="Intempéries", planned=False, effect="delay", severity="minor", scope=None,
                        duration=(60 * MIN, 240 * MIN), extra=(60, 240), text="conditions météo dégradées"),
    "incident_voyageur": dict(label="Incident voyageur", planned=False, effect="delay", severity="minor", scope=(1, 2),
                              duration=(5 * MIN, 20 * MIN), extra=(30, 150), text="incident voyageur à {a}"),
    "malaise_voyageur": dict(label="Malaise voyageur", planned=False, effect="delay", severity="minor", scope=(1, 1),
                             duration=(5 * MIN, 20 * MIN), extra=(30, 120),
                             text="prise en charge d'un voyageur malade à {a}"),
}
# Fréquence relative des causes imprévues (les incidents voyageurs sont bien plus courants
# que les accidents de personne) ; « intempéries » dépend en plus de la pluie.
UNPLANNED_WEIGHTS = {"incident_voyageur": 6, "malaise_voyageur": 5, "panne_materiel": 3, "signalisation": 3,
                     "colis_suspect": 2, "accident_personne": 1, "intemperies": 0.2}
PLANNED = sorted(k for k, c in CATEGORIES.items() if c["planned"])
UNPLANNED = sorted(k for k, c in CATEGORIES.items() if not c["planned"])


def hour_paris(ts_ms: int, tz_offset_h: int = 1) -> int:
    return ((ts_ms // 3_600_000) + tz_offset_h) % 24


def is_rush(ts_ms: int) -> bool:
    hour = hour_paris(ts_ms)
    return any(start <= hour < end for start, end in RUSH_HOURS)


@dataclass
class Disruption:
    disruption_id: str
    line_ref: str
    category: str
    planned: bool
    effect: str
    severity: str
    message: str
    stop_from: int
    stop_to: int
    announced_ms: int
    start_ms: int
    end_ms: int
    extra_delay_s: int
    service_ratio: float = 1.0
    status: str = "announced"

    def covers(self, stop_idx: int) -> bool:
        return self.stop_from <= stop_idx <= self.stop_to

    def active(self, now_ms: int) -> bool:
        return self.start_ms <= now_ms < self.end_ms


@dataclass
class Trip:
    trip_id: str
    line: Line
    direction: int  # 0 = sens du référentiel, 1 = sens inverse
    start_ms: int
    next_idx: int = 0
    delay_s: float = 0.0
    stops: tuple = field(default=())

    def scheduled_ms(self, idx: int) -> int:
        return self.start_ms + idx * self.line.run_s * 1000

    def expected_ms(self, idx: int) -> int:
        return self.scheduled_ms(idx) + int(self.delay_s * 1000)


class Simulator:
    # Ordres de grandeur à l'échelle du réseau entier (réglables) :
    UNPLANNED_PER_HOUR = 8.0   # incidents imprévus par heure sur tout le réseau
    PLANNED_PER_HOUR = 1.5     # annonces de travaux / grèves / manifestations / événements par heure

    def __init__(self, seed: int | None = None, rain_mm: float = 0.0,
                 disruption_rate: float | None = None, planned_rate: float | None = None):
        self.rng = random.Random(seed)
        self.rain_mm = rain_mm
        n = max(1, len(LINES))
        # Probabilités par ligne et par seconde simulée, déduites des fréquences réseau.
        self.disruption_rate = disruption_rate if disruption_rate is not None else self.UNPLANNED_PER_HOUR / 3600 / n
        self.planned_rate = planned_rate if planned_rate is not None else self.PLANNED_PER_HOUR / 3600 / n
        self.trips: list[Trip] = []
        self.disruptions: dict[str, Disruption] = {}
        self._next_departure: dict[tuple[str, int], int] = {}
        self._trip_seq = 0
        self._dis_seq = 0
        self._last_ms: int | None = None

    # --- API publique ---------------------------------------------------------------------------
    def advance(self, now_ms: int) -> list[dict]:
        """Fait avancer la simulation jusqu'à `now_ms` et renvoie les événements produits."""
        events: list[dict] = []
        if self._last_ms is None:
            self._last_ms = now_ms
            for line in LINES:
                for direction in (0, 1):
                    self._next_departure[(line.line_ref, direction)] = now_ms
        elapsed_s = max(0.0, (now_ms - self._last_ms) / 1000)
        self._last_ms = now_ms

        events += self._update_disruptions(now_ms, elapsed_s)
        self._spawn_trips(now_ms)
        events += self._move_trips(now_ms)
        return events

    # --- Reprise après redémarrage ------------------------------------------------------------------
    def export_state(self) -> dict:
        """Horloge simulée et perturbations en cours / annoncées (les courses, elles, se recréent)."""
        return {"sim_ms": self._last_ms, "disruptions": [asdict(d) for d in self.disruptions.values()]}

    def import_state(self, state: dict) -> int:
        """Restaure les perturbations encore valables ; renvoie l'horloge simulée sauvegardée."""
        for raw in state.get("disruptions", []):
            if raw["line_ref"] in LINES_BY_REF:  # ligne toujours présente dans le référentiel
                d = Disruption(**raw)
                self.disruptions[d.disruption_id] = d
        return int(state.get("sim_ms") or 0)

    def add_disruption(self, line_ref: str, category: str, now_ms: int, start_in_s: int = 0,
                       stop_from: int | None = None, stop_to: int | None = None) -> tuple[Disruption, dict]:
        """Crée une perturbation donnée (tests, scénarios de démo). Renvoie aussi l'événement d'annonce."""
        dis = self._new_disruption(LINES_BY_REF[line_ref], category, now_ms, start_in_s)
        if stop_from is not None:
            dis.stop_from = stop_from
        if stop_to is not None:
            dis.stop_to = stop_to
        self.disruptions[dis.disruption_id] = dis
        status = "announced" if dis.start_ms > now_ms else "open"
        dis.status = status
        return dis, self._disruption_event(dis, status, now_ms)

    # --- Perturbations ----------------------------------------------------------------------------
    def _p(self, rate: float, elapsed_s: float) -> bool:
        return self.rng.random() < 1 - (1 - rate) ** elapsed_s

    def _update_disruptions(self, now_ms: int, elapsed_s: float) -> list[dict]:
        events = []
        for dis_id, dis in list(self.disruptions.items()):
            if dis.status == "announced" and now_ms >= dis.start_ms:
                dis.status = "open"
                events.append(self._disruption_event(dis, "open", now_ms))
            if dis.status == "open" and now_ms >= dis.end_ms:
                events.append(self._disruption_event(dis, "closed", now_ms))
                del self.disruptions[dis_id]

        for line in LINES:
            mine = [d for d in self.disruptions.values() if d.line_ref == line.line_ref]
            # Au plus une perturbation prévue annoncée/en cours par ligne.
            if not any(d.planned for d in mine) and self._p(self.planned_rate, elapsed_s):
                cat = self.rng.choice(PLANNED)
                lead = self.rng.randint(*CATEGORIES[cat]["lead"])
                dis = self._new_disruption(line, cat, now_ms, lead)
                self.disruptions[dis.disruption_id] = dis
                events.append(self._disruption_event(dis, "announced", now_ms))
            # Au plus une perturbation imprévue en cours par ligne ; la pluie rend les intempéries probables.
            if not any(not d.planned for d in mine):
                rate = self.disruption_rate * (1 + self.rain_mm)
                if self._p(rate, elapsed_s):
                    weights = [UNPLANNED_WEIGHTS[c] + (4 * self.rain_mm if c == "intemperies" else 0) for c in UNPLANNED]
                    cat = self.rng.choices(UNPLANNED, weights=weights)[0]
                    dis = self._new_disruption(line, cat, now_ms, 0)
                    dis.status = "open"
                    self.disruptions[dis.disruption_id] = dis
                    events.append(self._disruption_event(dis, "open", now_ms))
        return events

    def _new_disruption(self, line: Line, category: str, now_ms: int, start_in_s: int) -> Disruption:
        self._dis_seq += 1
        spec = CATEGORIES[category]
        n = len(line.stops)
        if spec["scope"] is None:
            a, b = 0, n - 1
        else:
            width = self.rng.randint(*spec["scope"])
            a = self.rng.randrange(n)
            b = min(n - 1, a + width - 1)
        ratio = round(self.rng.uniform(*spec["ratio"]), 2) if "ratio" in spec else 1.0
        text = spec["text"].format(a=line.stops[a].name, b=line.stops[b].name, pct=round(ratio * 100))
        start = now_ms + start_in_s * 1000
        return Disruption(
            disruption_id=f"SIM-{line.line_ref}-{now_ms}-{self._dis_seq}",
            line_ref=line.line_ref, category=category, planned=spec["planned"], effect=spec["effect"],
            severity=spec["severity"], message=f"{line.name} — {spec['label']} : {text}",
            stop_from=a, stop_to=b, announced_ms=now_ms, start_ms=start,
            end_ms=start + self.rng.randint(*spec["duration"]) * 1000,
            extra_delay_s=self.rng.randint(*spec["extra"]), service_ratio=ratio,
        )

    @staticmethod
    def _disruption_event(dis: Disruption, status: str, now_ms: int) -> dict:
        line = LINES_BY_REF[dis.line_ref]
        return {
            "type": "disruption",
            "disruption_id": dis.disruption_id,
            "status": status,  # announced | open | closed
            "line_ref": dis.line_ref,
            "line_name": line.name,
            "category": dis.category,
            "cause": CATEGORIES[dis.category]["label"],
            "planned": dis.planned,
            "effect": dis.effect,
            "severity": dis.severity,
            "service_ratio": dis.service_ratio,
            "message": dis.message,
            "stop_from": line.stops[dis.stop_from].stop_id,
            "stop_to": line.stops[dis.stop_to].stop_id,
            "announced_time": dis.announced_ms,
            "start_time": dis.start_ms,
            "end_time": dis.end_ms,
            "event_time": now_ms,
            "source": "simulator",
        }

    def _active_on(self, line_ref: str, now_ms: int) -> list[Disruption]:
        return [d for d in self.disruptions.values() if d.line_ref == line_ref and d.active(now_ms)]

    # --- Courses -------------------------------------------------------------------------------
    def _spawn_trips(self, now_ms: int) -> None:
        for line in LINES:
            headway = line.headway_s * (0.6 if is_rush(now_ms) else 1.0)
            for direction in (0, 1):
                key = (line.line_ref, direction)
                while self._next_departure[key] <= now_ms:
                    dep = self._next_departure[key]
                    self._next_departure[key] += int(headway * 1000)
                    # Grève : seule une fraction des départs est assurée.
                    ratio = min((d.service_ratio for d in self._active_on(line.line_ref, dep)
                                 if d.effect == "reduced_service"), default=1.0)
                    if ratio < 1.0 and self.rng.random() > ratio:
                        continue
                    self._trip_seq += 1
                    stops = line.stops if direction == 0 else tuple(reversed(line.stops))
                    self.trips.append(Trip(
                        # Unique même après un redémarrage : une seule course part d'un terminus à un instant donné.
                        trip_id=f"{line.line_ref}-{direction}-{dep}",
                        line=line, direction=direction, start_ms=dep, stops=stops,
                    ))

    def _segment_delay(self, trip: Trip, ref_idx: int, at_ms: int) -> tuple[float, str | None]:
        delta = self.rng.gauss(0, 12)
        if is_rush(at_ms):
            delta += self.rng.uniform(0, 18)
        delta += self.rain_mm * self.rng.uniform(1.5, 4.0)
        cause = None
        for dis in self._active_on(trip.line.line_ref, at_ms):
            if dis.covers(ref_idx) or dis.effect == "reduced_service":
                share = 1.0 if dis.effect in ("delay", "interrupted") else 0.5
                delta += dis.extra_delay_s * share * self.rng.uniform(0.5, 1.0) / max(1, dis.stop_to - dis.stop_from)
                cause = dis.disruption_id
        return delta, cause

    def _stop_closed(self, trip: Trip, ref_idx: int, at_ms: int) -> str | None:
        for dis in self._active_on(trip.line.line_ref, at_ms):
            if dis.effect in ("interrupted", "stations_closed") and dis.covers(ref_idx):
                return dis.disruption_id
        return None

    def _move_trips(self, now_ms: int) -> list[dict]:
        events = []
        alive = []
        for trip in self.trips:
            while trip.next_idx < len(trip.stops) and trip.expected_ms(trip.next_idx) <= now_ms:
                idx = trip.next_idx
                stop = trip.stops[idx]
                ref_idx = idx if trip.direction == 0 else len(trip.stops) - 1 - idx
                closed_by = self._stop_closed(trip, ref_idx, now_ms)
                delta, delayed_by = self._segment_delay(trip, ref_idx, now_ms)
                events.append({
                    "type": "passage",
                    "event_id": f"{trip.trip_id}:{stop.stop_id}",
                    "status": "skipped" if closed_by else "served",
                    "disruption_id": closed_by or delayed_by,
                    "line_ref": trip.line.line_ref,
                    "line_name": trip.line.name,
                    "mode": trip.line.mode,
                    "trip_id": trip.trip_id,
                    "direction": trip.direction,
                    "destination": trip.stops[-1].name,
                    "stop_id": stop.stop_id,
                    "stop_name": stop.name,
                    "lat": stop.lat,
                    "lon": stop.lon,
                    "scheduled_time": trip.scheduled_ms(idx),
                    "expected_time": trip.expected_ms(idx),
                    "delay_s": round(trip.delay_s),
                    "event_time": now_ms,
                    "source": "simulator",
                })
                trip.delay_s = max(-60.0, trip.delay_s + delta)
                trip.next_idx += 1
            if trip.next_idx < len(trip.stops):
                alive.append(trip)
        self.trips = alive
        return events
