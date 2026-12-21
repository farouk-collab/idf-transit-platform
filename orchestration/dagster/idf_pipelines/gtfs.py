"""Lecture du GTFS statique d'IDFM (fonctions pures, testées sur un mini-GTFS).

On garde le réseau « structurant » (tram, métro, train/RER : route_type 0, 1, 2) et les bus
(route_type 3, pour les itinéraires et les départs ; le simulateur et le suivi Flink restent sur le
réseau structurant). Pour les horaires, une seule date de service : le fichier stop_times complet
dépasse le Go, il est donc lu par morceaux, filtré sur les courses du jour et écrit morceau par morceau.
"""
import io
import zipfile
from datetime import date

import pandas as pd

STRUCTURING_ROUTE_TYPES = {0: "tram", 1: "metro", 2: "rail"}
ROUTE_TYPES = {**STRUCTURING_ROUTE_TYPES, 3: "bus"}
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def read(zf: zipfile.ZipFile, name: str, **kw) -> pd.DataFrame:
    with zf.open(name) as f:
        return pd.read_csv(f, dtype=str, keep_default_na=False, **kw)


def lines(zf: zipfile.ZipFile, route_types: dict[int, str] = ROUTE_TYPES) -> pd.DataFrame:
    routes = read(zf, "routes.txt")
    routes = routes[routes["route_type"].astype(int).isin(route_types)]
    out = pd.DataFrame({
        "route_id": routes["route_id"],
        "line_ref": routes["route_id"].str.split(":").str[-1],  # "IDFM:C01742" → "C01742"
        "short_name": routes["route_short_name"],
        "long_name": routes["route_long_name"],
        "mode": routes["route_type"].astype(int).map(route_types),
        "color": routes.get("route_color", ""),
    })
    return out.reset_index(drop=True)


def stops(zf: zipfile.ZipFile) -> pd.DataFrame:
    df = read(zf, "stops.txt")
    return pd.DataFrame({
        "stop_id": df["stop_id"],
        "name": df["stop_name"],
        "lat": pd.to_numeric(df["stop_lat"], errors="coerce"),
        "lon": pd.to_numeric(df["stop_lon"], errors="coerce"),
        "location_type": pd.to_numeric(df.get("location_type", "0"), errors="coerce").fillna(0).astype(int),
        "parent_station": df.get("parent_station", ""),
    })


def active_services(zf: zipfile.ZipFile, day: date) -> set[str]:
    """Services qui circulent `day` : calendar.txt puis exceptions de calendar_dates.txt."""
    ymd = day.strftime("%Y%m%d")
    active: set[str] = set()
    names = set(zf.namelist())
    if "calendar.txt" in names:
        cal = read(zf, "calendar.txt")
        ok = (cal["start_date"] <= ymd) & (cal["end_date"] >= ymd) & (cal[WEEKDAYS[day.weekday()]] == "1")
        active |= set(cal.loc[ok, "service_id"])
    if "calendar_dates.txt" in names:
        ex = read(zf, "calendar_dates.txt")
        ex = ex[ex["date"] == ymd]
        active |= set(ex.loc[ex["exception_type"] == "1", "service_id"])
        active -= set(ex.loc[ex["exception_type"] == "2", "service_id"])
    return active


def _to_seconds(hms: pd.Series) -> pd.Series:
    # Les heures GTFS peuvent dépasser 24:00:00 (courses après minuit du même jour de service).
    parts = hms.str.split(":", expand=True).astype(int)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


TIMETABLE_COLUMNS = ["service_date", "route_id", "trip_id", "direction_id", "headsign",
                     "stop_id", "stop_sequence", "arrival_s", "departure_s"]


def timetable_chunks(zf: zipfile.ZipFile, day: date, route_ids: set[str], chunksize: int = 500_000):
    """Horaires du jour, morceau par morceau (mémoire bornée même avec les bus)."""
    trips = read(zf, "trips.txt")
    trips = trips[trips["route_id"].isin(route_ids) & trips["service_id"].isin(active_services(zf, day))]
    trips = trips[["trip_id", "route_id", "direction_id", "trip_headsign"]]
    keep = set(trips["trip_id"])
    with zf.open("stop_times.txt") as f:
        for chunk in pd.read_csv(io.TextIOWrapper(f, encoding="utf-8"), dtype=str, chunksize=chunksize,
                                 usecols=["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"]):
            chunk = chunk[chunk["trip_id"].isin(keep)].fillna("")
            # Bus : les arrêts intermédiaires sans horaire (interpolés par les applis) sont écartés ;
            # si seule l'arrivée ou le départ manque, on reprend l'autre.
            chunk["arrival_time"] = chunk["arrival_time"].where(chunk["arrival_time"] != "", chunk["departure_time"])
            chunk["departure_time"] = chunk["departure_time"].where(chunk["departure_time"] != "", chunk["arrival_time"])
            chunk = chunk[chunk["arrival_time"] != ""]
            if chunk.empty:
                continue
            st = chunk.merge(trips, on="trip_id")
            yield pd.DataFrame({
                "service_date": day,
                "route_id": st["route_id"],
                "trip_id": st["trip_id"],
                "direction_id": pd.to_numeric(st["direction_id"], errors="coerce").fillna(0).astype(int),
                "headsign": st["trip_headsign"],
                "stop_id": st["stop_id"],
                "stop_sequence": st["stop_sequence"].astype(int),
                "arrival_s": _to_seconds(st["arrival_time"]),
                "departure_s": _to_seconds(st["departure_time"]),
            })


def timetable(zf: zipfile.ZipFile, day: date, route_ids: set[str], chunksize: int = 500_000) -> pd.DataFrame:
    parts = list(timetable_chunks(zf, day, route_ids, chunksize))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=TIMETABLE_COLUMNS)


def display_name(mode: str, short_name: str) -> str:
    """Nom voyageur : « Métro 14 », « RER A », « Train H », « Tram T7 », « ORLYVAL »."""
    if mode == "metro":
        return f"Métro {short_name}"
    if mode == "rail":
        return f"RER {short_name}" if short_name in {"A", "B", "C", "D", "E"} else f"Train {short_name}"
    if mode == "bus":
        return f"Bus {short_name}"
    return short_name if short_name.upper().endswith("VAL") else f"Tram {short_name}"


def line_paths(tt: pd.DataFrame, stops_df: pd.DataFrame, lines_df: pd.DataFrame) -> list[dict]:
    """Pour chaque ligne : la course la plus longue du sens 0 = parcours de référence du simulateur,
    avec temps de parcours et intervalle médians mesurés dans les horaires réels."""
    out = []
    names = stops_df.set_index("stop_id")
    # Les TER ne sont pas exploités par IDFM : ils restent dans ref.lines mais pas dans le simulateur.
    keep = lines_df[lines_df["short_name"] != "TER"]["route_id"]
    for route_id, grp in tt[(tt["direction_id"] == 0) & tt["route_id"].isin(keep)].groupby("route_id"):
        sizes = grp.groupby("trip_id").size()
        trip = grp[grp["trip_id"] == sizes.idxmax()].sort_values("stop_sequence")
        if len(trip) < 2:
            continue
        run_s = int(trip["arrival_s"].diff().dropna().median())
        firsts = grp.groupby("trip_id")["departure_s"].min().sort_values()
        day = firsts[(firsts >= 10 * 3600) & (firsts < 16 * 3600)]  # intervalle en heure creuse
        headway = int(day.diff().dropna().median()) if len(day) > 2 else 600
        line = lines_df[lines_df["route_id"] == route_id].iloc[0]
        out.append({
            "line_ref": line["line_ref"],
            "name": display_name(line["mode"], line["short_name"]),
            "mode": line["mode"],
            "headway_s": max(60, headway),
            "run_s": max(30, run_s),
            "stops": [{"stop_id": s, "name": names.at[s, "name"], "lat": float(names.at[s, "lat"]),
                       "lon": float(names.at[s, "lon"])} for s in trip["stop_id"] if s in names.index],
        })
    return out
