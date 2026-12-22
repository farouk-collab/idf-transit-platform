"""Calcul d'itinéraires en mémoire : Connection Scan Algorithm (CSA) multi-critères, compilé avec numba.

Le réseau du jour (horaires GTFS) est chargé une fois en tableaux numpy : chaque « connexion » est un
tronçon d'une course entre deux arrêts consécutifs, triée par heure de départ. Une requête parcourt
ces connexions dans l'ordre à partir de l'heure de départ et garde, pour chaque nombre de véhicules
empruntés (1 à MAX_VEHICLES), l'arrivée la plus tôt : on obtient l'ensemble des meilleurs compromis
« durée / nombre de correspondances » (front de Pareto), en une seule passe.

Correspondances : sur le même quai (CHANGE_S de marge) ou à pied vers un arrêt proche (moins de
WALK_MAX_M à vol d'oiseau, détour compris), ce qui relie aussi des stations de noms différents
(Châtelet ↔ Châtelet - Les Halles, Gare du Nord ↔ Magenta…). Départ et arrivée acceptent de même
une courte marche.

Départ et arrivée peuvent aussi être un point (adresse, position) : on rejoint les arrêts proches à
pied (ACCESS_M["walk"]) ou à vélo (ACCESS_M["bike"], vitesse et stationnement compris), chacun avec
son propre temps d'accès. « Arriver avant » cherche par dichotomie le départ le plus tardif qui arrive
à l'heure, puis propose les options autour de ce départ.

Alternatives : on relance la recherche en écartant la ligne principale de chaque option trouvée,
pour proposer d'autres lignes plutôt que la même course aux départs suivants.

Référence : Dibbelt, Pajor, Strasser, Wagner, « Connection Scan Algorithm », ACM JEA 2018.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from numba import njit

MAX_VEHICLES = 4          # jusqu'à 3 correspondances
CHANGE_S = 120            # marge pour changer de ligne sur place
WALK_EXTRA_S = 60         # marge supplémentaire après une correspondance à pied
WALK_MAX_M = 400          # correspondance à pied : distance maximale à vol d'oiseau
WALK_SPEED = 1.25         # m/s
WALK_DETOUR = 1.3         # les rues ne sont pas en ligne droite
WINDOW_S = 3 * 3600       # horizon de recherche après l'heure de départ
SLACK_S = 30 * 60         # au-delà de la meilleure arrivée + 30 min, une option n'a plus d'intérêt
CLUSTER_DEG = (0.009, 0.013)  # ≈ 1 km : regroupe les quais d'une même station, écarte les homonymes
INF = 1 << 30
ORIGIN, ALIGHT, WALK = 1, 2, 3
ACCESS_M = {"walk": 1000, "bike": 3500}   # rayon d'accès depuis un point, selon le mode
BIKE_SPEED = 4.2          # m/s (≈ 15 km/h)
BIKE_PARK_S = 120         # attacher le vélo
ACCESS_MAX_STOPS = 80


def walk_seconds(meters: float) -> int:
    return max(60, round(meters * WALK_DETOUR / WALK_SPEED))


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2
         + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return 12_742_000 * math.asin(math.sqrt(a))


@njit(cache=True)
def _scan(c_dep, c_arr, c_from, c_to, c_trip, start, stop_at, t0, origin, origin_w, target_w,
          foot_ptr, foot_idx, foot_w, n_trips, banned, K, change_s, walk_extra_s, slack_s, window_s):
    n = target_w.shape[0]
    lab = np.full((K, n), INF, np.int32)
    lab_kind = np.zeros((K, n), np.int8)
    lab_from = np.full((K, n), -1, np.int32)
    lab_w = np.zeros((K, n), np.int32)
    min_lab = np.full(n, INF, np.int32)
    arr_t = np.full((K + 1, n), INF, np.int32)
    arr_b = np.full((K + 1, n), -1, np.int32)
    arr_g = np.full((K + 1, n), -1, np.int32)
    board = np.full((K, n_trips), -1, np.int32)
    boarded = np.zeros(n_trips, np.bool_)
    best_t = np.full(K + 1, INF, np.int32)
    best_s = np.full(K + 1, -1, np.int32)

    for i in range(origin.shape[0]):
        o = origin[i]
        t = t0 + origin_w[i]
        if t < lab[0, o]:
            lab[0, o] = t
            lab_kind[0, o] = ORIGIN
            min_lab[o] = t
    for i in range(origin.shape[0]):
        o = origin[i]
        if lab_kind[0, o] != ORIGIN:
            continue
        base = lab[0, o]
        for p in range(foot_ptr[o], foot_ptr[o + 1]):
            nb, w = foot_idx[p], foot_w[p]
            if base + w < lab[0, nb]:
                lab[0, nb] = base + w
                lab_kind[0, nb] = WALK
                lab_from[0, nb] = o
                lab_w[0, nb] = w
                if base + w < min_lab[nb]:
                    min_lab[nb] = base + w

    cutoff = t0 + window_s
    for gi in range(start, stop_at):
        dep = c_dep[gi]
        if dep > cutoff:
            break
        trip = c_trip[gi]
        if banned[trip]:
            continue
        u = c_from[gi]
        if not boarded[trip] and min_lab[u] > dep:
            continue
        arr = c_arr[gi]
        v = c_to[gi]
        for k in range(K):
            b = board[k, trip]
            if b < 0:
                if lab[k, u] > dep:
                    continue
                board[k, trip] = gi
                b = gi
                boarded[trip] = True
            kk = k + 1
            if arr_t[kk, v] <= arr:
                continue
            arr_t[kk, v] = arr
            arr_b[kk, v] = b
            arr_g[kk, v] = gi
            if kk < K:
                t = arr + change_s
                if t < lab[kk, v]:
                    lab[kk, v] = t
                    lab_kind[kk, v] = ALIGHT
                    if t < min_lab[v]:
                        min_lab[v] = t
                for p in range(foot_ptr[v], foot_ptr[v + 1]):
                    nb, w = foot_idx[p], foot_w[p]
                    t = arr + w + walk_extra_s
                    if t < lab[kk, nb]:
                        lab[kk, nb] = t
                        lab_kind[kk, nb] = WALK
                        lab_from[kk, nb] = v
                        lab_w[kk, nb] = w
                        if t < min_lab[nb]:
                            min_lab[nb] = t
            tw = target_w[v]
            if tw >= 0 and arr + tw < best_t[kk]:
                best_t[kk] = arr + tw
                best_s[kk] = v
                if arr + tw + slack_s < cutoff:
                    cutoff = arr + tw + slack_s
    return best_t, best_s, arr_t, arr_b, arr_g, lab_kind, lab_from, lab_w


@dataclass
class Place:
    """Départ ou arrivée : les arrêts utilisables et le temps (s) pour les rejoindre ou en repartir.
    point : None pour une station, (lat, lon) pour une adresse ou une position."""
    name: str
    stops: dict[int, int]
    point: tuple[float, float] | None = None
    mode: str = "walk"


@dataclass
class Network:
    """Réseau d'un jour de service, prêt pour le CSA."""
    stop_ids: list[str]
    stop_names: list[str]
    stop_lat: list[float]
    stop_lon: list[float]
    trip_ids: list[str]
    trip_routes: list[str]
    trip_route_code: np.ndarray   # int32 : ligne de chaque course
    route_codes: dict[str, int]
    c_dep: np.ndarray             # int32, trié
    c_arr: np.ndarray
    c_from: np.ndarray
    c_to: np.ndarray
    c_trip: np.ndarray
    c_seq_from: np.ndarray
    c_seq_to: np.ndarray
    foot_ptr: np.ndarray = field(default_factory=lambda: np.zeros(1, np.int32))   # voisins à pied (CSR)
    foot_idx: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int32))
    foot_w: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int32))
    by_name: dict[str, list[int]] = field(default_factory=dict)

    @property
    def connections(self) -> int:
        return len(self.c_dep)

    # --- construction ---
    @classmethod
    def build(cls, timetable: pd.DataFrame, stops: pd.DataFrame) -> Network:
        """timetable : trip_id, route_id, stop_id, stop_sequence, arrival_s, departure_s.
        stops : stop_id, name, lat, lon (quais, location_type = 0)."""
        stops = stops.dropna(subset=["lat", "lon"]).drop_duplicates("stop_id").reset_index(drop=True)
        tt = timetable[timetable["stop_id"].isin(stops["stop_id"])]
        tt = tt.sort_values(["trip_id", "stop_sequence"], kind="stable")
        # Seuls les arrêts desservis ce jour-là servent au calcul.
        used = stops[stops["stop_id"].isin(tt["stop_id"].unique())].reset_index(drop=True)
        stop_index = pd.Series(np.arange(len(used), dtype=np.int32), index=used["stop_id"])
        trip_codes, trip_ids = pd.factorize(tt["trip_id"])
        trip_routes = tt.groupby(trip_codes, sort=True)["route_id"].first().tolist()
        route_codes = {r: i for i, r in enumerate(sorted(set(trip_routes)))}

        s = stop_index.reindex(tt["stop_id"]).to_numpy(np.int32)
        t = trip_codes.astype(np.int32)
        seq = tt["stop_sequence"].to_numpy(np.int32)
        dep = tt["departure_s"].to_numpy(np.int32)
        arr = tt["arrival_s"].to_numpy(np.int32)
        same = t[:-1] == t[1:]
        order = np.argsort(dep[:-1][same], kind="stable")
        pick = lambda a: np.ascontiguousarray(a[order])  # noqa: E731
        net = cls(
            stop_ids=used["stop_id"].tolist(), stop_names=used["name"].tolist(),
            stop_lat=used["lat"].astype(float).tolist(), stop_lon=used["lon"].astype(float).tolist(),
            trip_ids=list(trip_ids), trip_routes=trip_routes,
            trip_route_code=np.array([route_codes[r] for r in trip_routes], np.int32), route_codes=route_codes,
            c_dep=pick(dep[:-1][same]), c_arr=pick(arr[1:][same]),
            c_from=pick(s[:-1][same]), c_to=pick(s[1:][same]), c_trip=pick(t[:-1][same]),
            c_seq_from=pick(seq[:-1][same]), c_seq_to=pick(seq[1:][same]),
        )
        net._footpaths()
        for i, name in enumerate(net.stop_names):
            net.by_name.setdefault(name, []).append(i)
        return net

    def _footpaths(self) -> None:
        """Arrêts à moins de WALK_MAX_M les uns des autres (grille, pour éviter le calcul n²)."""
        lat = np.radians(np.array(self.stop_lat))
        lon = np.radians(np.array(self.stop_lon))
        cell = WALK_MAX_M / 111_000
        ki = np.floor(np.degrees(lat) / cell).astype(np.int64)
        kj = np.floor(np.degrees(lon) / (cell * 1.5)).astype(np.int64)
        grid: dict[tuple[int, int], list[int]] = {}
        for i, key in enumerate(zip(ki.tolist(), kj.tolist(), strict=True)):
            grid.setdefault(key, []).append(i)
        cells = {k: np.array(v, np.int32) for k, v in grid.items()}
        rows: list[np.ndarray] = []
        weights: list[np.ndarray] = []
        counts = np.zeros(len(self.stop_ids), np.int32)
        for (ci, cj), members in cells.items():
            cand = np.concatenate([cells[(ci + a, cj + b)] for a in (-1, 0, 1) for b in (-1, 0, 1)
                                   if (ci + a, cj + b) in cells])
            # distances (haversine) entre les arrêts de la cellule et ceux des cellules voisines
            la1, lo1 = lat[members][:, None], lon[members][:, None]
            la2, lo2 = lat[cand][None, :], lon[cand][None, :]
            h = np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2
            d = 12_742_000 * np.arcsin(np.sqrt(h))
            for r, i in enumerate(members.tolist()):
                ok = (d[r] <= WALK_MAX_M) & (cand != i)
                nb = cand[ok]
                rows.append(nb)
                weights.append(np.maximum(60, np.round(d[r][ok] * WALK_DETOUR / WALK_SPEED)).astype(np.int32))
                counts[i] = len(nb)
        # remet les listes dans l'ordre des arrêts (format CSR)
        order_members = np.concatenate([m for m in cells.values()])
        ptr = np.zeros(len(self.stop_ids) + 1, np.int32)
        ptr[1:] = np.cumsum(counts)
        idx = np.zeros(ptr[-1], np.int32)
        w = np.zeros(ptr[-1], np.int32)
        for i, nb, ww in zip(order_members.tolist(), rows, weights, strict=True):
            idx[ptr[i]:ptr[i + 1]] = nb
            w[ptr[i]:ptr[i + 1]] = ww
        self.foot_ptr, self.foot_idx, self.foot_w = ptr, idx, w

    def neighbors(self, s: int) -> list[tuple[int, int]]:
        a, b = self.foot_ptr[s], self.foot_ptr[s + 1]
        return list(zip(self.foot_idx[a:b].tolist(), self.foot_w[a:b].tolist(), strict=True))

    # --- stations ---
    def station(self, name: str) -> list[int]:
        """Quais d'une station : le groupe le plus dense parmi les arrêts de ce nom (écarte les homonymes)."""
        idx = self.by_name.get(name, [])
        if len(idx) <= 1:
            return idx
        dlat, dlon = CLUSTER_DEG
        near = lambda a, b: (abs(self.stop_lat[a] - self.stop_lat[b]) < dlat  # noqa: E731
                             and abs(self.stop_lon[a] - self.stop_lon[b]) < dlon)
        center = max(idx, key=lambda a: sum(near(a, b) for b in idx))
        return [b for b in idx if near(center, b)]

    # --- calcul ---
    def place(self, name: str) -> Place:
        return Place(name, {s: 0 for s in self.station(name)})

    def point_place(self, lat: float, lon: float, name: str, mode: str = "walk") -> Place:
        """Arrêts autour d'un point, avec le temps pour les rejoindre à pied ou à vélo."""
        if not hasattr(self, "_lat_r"):
            self._lat_r, self._lon_r = np.radians(np.array(self.stop_lat)), np.radians(np.array(self.stop_lon))
        la, lo = math.radians(lat), math.radians(lon)
        h = (np.sin((self._lat_r - la) / 2) ** 2
             + math.cos(la) * np.cos(self._lat_r) * np.sin((self._lon_r - lo) / 2) ** 2)
        d = 12_742_000 * np.arcsin(np.sqrt(h))
        radius = ACCESS_M[mode]
        idx = np.flatnonzero(d <= radius)
        if len(idx) == 0:                       # rien dans le rayon : les arrêts les plus proches
            idx = np.argsort(d)[:3]
        idx = idx[np.argsort(d[idx])][:ACCESS_MAX_STOPS]
        if mode == "bike":
            secs = np.round(d[idx] * WALK_DETOUR / BIKE_SPEED) + BIKE_PARK_S
        else:
            secs = np.maximum(60, np.round(d[idx] * WALK_DETOUR / WALK_SPEED))
        return Place(name, dict(zip(idx.tolist(), secs.astype(int).tolist(), strict=True)), (lat, lon), mode)

    def search(self, origin: list[int] | Place, target: list[int] | Place, t0: int,
               banned_routes: set[str] | None = None) -> list[list[dict]]:
        """Meilleure arrivée pour chaque nombre de véhicules (front de Pareto), sous forme de tronçons."""
        o = origin if isinstance(origin, Place) else Place("", {s: 0 for s in origin})
        d = target if isinstance(target, Place) else Place("", {s: 0 for s in target})
        if not o.stops or not d.stops or (d.point is None and o.point is None and set(d.stops) & set(o.stops)):
            return []
        n = len(self.stop_ids)
        target_w = np.full(n, -1, np.int32)
        target_dest = np.full(n, -1, np.int32)
        if d.point is not None:                 # arrivée à une adresse : marche finale depuis les arrêts proches
            for s, w in d.stops.items():
                target_w[s], target_dest[s] = w, -2
        else:                                   # arrivée à une station : marche possible depuis les arrêts voisins
            for s in d.stops:
                target_w[s], target_dest[s] = 0, s
            for s in d.stops:
                for nb, w in self.neighbors(s):
                    if target_w[nb] < 0 or w < target_w[nb]:
                        target_w[nb], target_dest[nb] = w, s
        codes = [self.route_codes[r] for r in (banned_routes or ()) if r in self.route_codes]
        banned = np.isin(self.trip_route_code, np.array(codes, np.int32))
        start = int(np.searchsorted(self.c_dep, t0, side="left"))
        stop_at = int(np.searchsorted(self.c_dep, t0 + WINDOW_S, side="right"))
        best_t, best_s, arr_t, arr_b, arr_g, lab_kind, lab_from, lab_w = _scan(
            self.c_dep, self.c_arr, self.c_from, self.c_to, self.c_trip, start, stop_at, t0,
            np.array(list(o.stops), np.int32), np.array(list(o.stops.values()), np.int32), target_w, self.foot_ptr, self.foot_idx, self.foot_w,
            len(self.trip_ids), banned, MAX_VEHICLES, CHANGE_S, WALK_EXTRA_S, SLACK_S, WINDOW_S)
        journeys, best_so_far = [], INF
        for kk in range(1, MAX_VEHICLES + 1):
            if best_s[kk] >= 0 and best_t[kk] < best_so_far:  # front de Pareto
                best_so_far = int(best_t[kk])
                journeys.append(self._legs(kk, int(best_s[kk]), arr_t, arr_b, arr_g, lab_kind, lab_from, lab_w,
                                           int(target_w[best_s[kk]]), int(target_dest[best_s[kk]]), o, d))
        return journeys

    def _point(self, s: int, t: int) -> dict:
        return {"stop_id": self.stop_ids[s], "name": self.stop_names[s], "lat": self.stop_lat[s],
                "lon": self.stop_lon[s], "arrival_s": t, "departure_s": t}

    def _walk(self, a: int, b: int, w: int, t: int) -> dict:
        return {"mode": "walk", "line_ref": None, "short_name": None, "color": None,
                "destination": self.stop_names[b], "walk_s": w, "departure_s": t, "arrival_s": t + w,
                "stops": [self._point(a, t), self._point(b, t + w)]}

    def _access(self, place: Place, s: int, w: int, t: int, inbound: bool) -> dict:
        """Tronçon entre un point (adresse, position) et un arrêt, à pied ou à vélo."""
        pt = {"stop_id": None, "name": place.name, "lat": place.point[0], "lon": place.point[1]}
        a, b = (self._point(s, t), {**pt, "arrival_s": t + w, "departure_s": t + w}) if inbound else \
               ({**pt, "arrival_s": t, "departure_s": t}, self._point(s, t + w))
        return {"mode": place.mode, "line_ref": None, "short_name": None, "color": None,
                "destination": b["name"], "walk_s": w, "departure_s": t, "arrival_s": t + w, "stops": [a, b]}

    def _legs(self, kk, last, arr_t, arr_b, arr_g, lab_kind, lab_from, lab_w, final_w, final_dest,
              origin: Place | None = None, dest: Place | None = None) -> list[dict]:
        legs: list[dict] = []
        k, s = kk, last
        while k > 0:
            b, g = int(arr_b[k, s]), int(arr_g[k, s])
            trip = int(self.c_trip[b])
            u = int(self.c_from[b])
            legs.append({"trip_id": self.trip_ids[trip], "route_id": self.trip_routes[trip],
                         "seq_from": int(self.c_seq_from[b]), "seq_to": int(self.c_seq_to[g]),
                         "departure_s": int(self.c_dep[b]), "arrival_s": int(self.c_arr[g])})
            if lab_kind[k - 1, u] == WALK:
                frm, w = int(lab_from[k - 1, u]), int(lab_w[k - 1, u])
                start = int(arr_t[k - 1, frm]) if k - 1 > 0 else int(self.c_dep[b]) - w - WALK_EXTRA_S
                legs.append(self._walk(frm, u, w, start))
                s = frm
            else:
                s = u
            k -= 1
        legs.reverse()
        if origin is not None and origin.point is not None and s in origin.stops:
            w = origin.stops[s]
            legs.insert(0, self._access(origin, s, w, legs[0]["departure_s"] - w, inbound=False))
        if final_dest == -2 and dest is not None and dest.point is not None:
            legs.append(self._access(dest, last, final_w, legs[-1]["arrival_s"], inbound=True))
        elif final_w:
            legs.append(self._walk(last, final_dest, final_w, legs[-1]["arrival_s"]))
        return legs


def _signature(legs: list[dict]) -> tuple:
    return tuple(leg["route_id"] for leg in legs if leg.get("route_id"))


def _main_route(legs: list[dict]) -> str:
    rides = [leg for leg in legs if leg.get("route_id")]
    return max(rides, key=lambda leg: leg["arrival_s"] - leg["departure_s"])["route_id"]


def _resolve(net: Network, p: str | Place) -> Place:
    return p if isinstance(p, Place) else net.place(p)


def plan(net: Network, origin: str | Place, destination: str | Place, t0: int, limit: int = 5,
         arrive_by: bool = False) -> list[list[dict]]:
    """Options variées : le front de Pareto, puis des alternatives sans la ligne principale de chaque
    option déjà trouvée, puis les départs suivants si cela ne suffit pas.
    arrive_by : t0 est l'heure d'arrivée au plus tard ; on part le plus tard possible."""
    o, d = _resolve(net, origin), _resolve(net, destination)
    if arrive_by:
        return _plan_arrive_by(net, o, d, t0, limit)
    return _options(net, o, d, t0, limit)


def _earliest(net: Network, o: Place, d: Place, t0: int) -> int:
    return min((legs[-1]["arrival_s"] for legs in net.search(o, d, t0)), default=INF)


def _plan_arrive_by(net: Network, o: Place, d: Place, deadline: int, limit: int) -> list[list[dict]]:
    lo, hi = max(0, deadline - WINDOW_S), deadline
    if _earliest(net, o, d, lo) > deadline:
        return []
    while hi - lo > 60:                         # l'arrivée la plus tôt croît avec l'heure de départ
        mid = (lo + hi) // 2
        if _earliest(net, o, d, mid) <= deadline:
            lo = mid
        else:
            hi = mid
    found: dict[tuple, list[dict]] = {}
    for t in (lo, lo - 15 * 60, lo - 30 * 60):
        for legs in _options(net, o, d, max(0, t), limit):
            if legs[-1]["arrival_s"] <= deadline:
                found.setdefault(tuple(leg.get("trip_id") for leg in legs), legs)
        if len(found) >= limit:
            break
    return sorted(found.values(), key=lambda x: (-x[0]["departure_s"], x[-1]["arrival_s"]))[:limit]


def _options(net: Network, o: Place, d: Place, t0: int, limit: int) -> list[list[dict]]:
    found: dict[tuple, list[dict]] = {}

    def add(batch: list[list[dict]]) -> None:
        for legs in batch:
            sig = _signature(legs)
            if sig and (sig not in found or legs[-1]["arrival_s"] < found[sig][-1]["arrival_s"]):
                found[sig] = legs

    add(net.search(o, d, t0))
    if not found:
        return []
    tried: set[str] = set()
    for _ in range(limit):
        if len(found) >= limit:
            break
        queue = [r for r in (_main_route(legs) for legs in sorted(found.values(), key=lambda x: x[-1]["arrival_s"]))
                 if r not in tried]
        if not queue:
            break
        tried.add(queue[0])
        add(net.search(o, d, t0, banned_routes={queue[0]}))
    if len(found) < limit:
        best = min(found.values(), key=lambda x: x[-1]["arrival_s"])
        first_ride = next(leg["departure_s"] for leg in best if leg.get("route_id"))
        known = {tuple(leg.get("trip_id") for leg in x) for x in found.values()}
        for legs in net.search(o, d, first_ride + 60):
            trips = tuple(leg.get("trip_id") for leg in legs)
            if len(found) >= limit:
                break
            if trips not in known:
                known.add(trips)
                found[(*_signature(legs), legs[0]["departure_s"])] = legs
    options = sorted(found.values(), key=lambda x: (x[-1]["arrival_s"], len(x)))
    return options[:limit]
