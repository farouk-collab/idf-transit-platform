"""Référentiel des lignes simulées.

Par défaut, quatre lignes codées en dur (coordonnées approximatives). Si le fichier produit
par Dagster à partir du GTFS officiel d'IDFM existe (`REFERENCE_PATH`, étape E2), on l'utilise :
toutes les lignes de métro, RER/train et tram, avec leurs vrais arrêts, temps de parcours et
intervalles mesurés dans les horaires théoriques.

Les identifiants de ligne suivent le format IDFM (« C0xxxx »).
"""
import json
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Stop:
    stop_id: str
    name: str
    lat: float
    lon: float


@dataclass(frozen=True)
class Line:
    line_ref: str
    name: str
    mode: str  # metro | rer
    headway_s: int  # intervalle théorique entre deux passages en heure creuse
    run_s: int  # temps de parcours moyen entre deux arrêts
    stops: tuple[Stop, ...]


def _stops(prefix: str, rows: list[tuple[str, float, float]]) -> tuple[Stop, ...]:
    return tuple(Stop(f"{prefix}:{i:02d}", name, lat, lon) for i, (name, lat, lon) in enumerate(rows))


DEFAULT_LINES: tuple[Line, ...] = (
    Line("C01384", "Métro 14", "metro", 180, 100, _stops("M14", [
        ("Saint-Denis Pleyel", 48.9187, 2.3436),
        ("Saint-Lazare", 48.8754, 2.3254),
        ("Madeleine", 48.8701, 2.3245),
        ("Pyramides", 48.8657, 2.3341),
        ("Châtelet", 48.8584, 2.3474),
        ("Gare de Lyon", 48.8443, 2.3730),
        ("Bercy", 48.8401, 2.3794),
        ("Bibliothèque François Mitterrand", 48.8299, 2.3762),
        ("Olympiades", 48.8270, 2.3670),
        ("Maison Blanche", 48.8222, 2.3586),
        ("Villejuif - Gustave Roussy", 48.7947, 2.3510),
        ("Chevilly-Larue", 48.7700, 2.3570),
        ("Thiais - Orly", 48.7600, 2.3720),
        ("Aéroport d'Orly", 48.7286, 2.3594),
    ])),
    Line("C01371", "Métro 1", "metro", 150, 90, _stops("M1", [
        ("La Défense", 48.8919, 2.2380),
        ("Charles de Gaulle - Étoile", 48.8738, 2.2950),
        ("Concorde", 48.8656, 2.3212),
        ("Châtelet", 48.8584, 2.3474),
        ("Gare de Lyon", 48.8443, 2.3730),
        ("Nation", 48.8483, 2.3959),
        ("Château de Vincennes", 48.8443, 2.4401),
    ])),
    Line("C01742", "RER A", "rer", 300, 240, _stops("RERA", [
        ("Saint-Germain-en-Laye", 48.8983, 2.0950),
        ("La Défense", 48.8919, 2.2380),
        ("Charles de Gaulle - Étoile", 48.8738, 2.2950),
        ("Auber", 48.8721, 2.3297),
        ("Châtelet - Les Halles", 48.8619, 2.3470),
        ("Gare de Lyon", 48.8443, 2.3730),
        ("Nation", 48.8483, 2.3959),
        ("Vincennes", 48.8473, 2.4330),
        ("Marne-la-Vallée - Chessy", 48.8706, 2.7826),
    ])),
    Line("C01743", "RER B", "rer", 360, 260, _stops("RERB", [
        ("Aéroport Charles de Gaulle 2 TGV", 49.0040, 2.5710),
        ("Gare du Nord", 48.8809, 2.3553),
        ("Châtelet - Les Halles", 48.8619, 2.3470),
        ("Denfert-Rochereau", 48.8339, 2.3324),
        ("Cité Universitaire", 48.8209, 2.3383),
        ("Bourg-la-Reine", 48.7800, 2.3125),
        ("Antony", 48.7546, 2.3009),
        ("Massy - Palaiseau", 48.7254, 2.2585),
    ])),
)



def load_gtfs_reference(path: Path) -> tuple[Line, ...]:
    data = json.loads(path.read_text(encoding="utf-8"))
    lines = []
    for item in data:
        stops = tuple(Stop(s["stop_id"], s["name"], s["lat"], s["lon"]) for s in item["stops"])
        if len(stops) >= 2:
            lines.append(Line(item["line_ref"], item["name"], item["mode"], item["headway_s"], item["run_s"], stops))
    return tuple(lines)


def load_lines() -> tuple[Line, ...]:
    path = Path(os.getenv("REFERENCE_PATH", "/data/reference/lines.json"))
    if path.exists():
        lines = load_gtfs_reference(path)
        if lines:
            return lines
    return DEFAULT_LINES


LINES: tuple[Line, ...] = load_lines()
LINES_BY_REF = {line.line_ref: line for line in LINES}
