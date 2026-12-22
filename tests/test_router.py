"""CSA sur un mini-réseau : direct, correspondance sur place, correspondance à pied, homonymes."""
import pandas as pd

from app.router import Network, plan

H = 8 * 3600

# Ligne L1 : A → B → C ; ligne L2 : C → D ; ligne L3 : E → F, E étant à ~150 m de C.
# Ligne L4 : A → D en direct mais lente. Un arrêt « A » homonyme à 30 km.
STOPS = pd.DataFrame([
    ("a", "A", 48.85, 2.30), ("b", "B", 48.85, 2.31), ("c", "C", 48.85, 2.32), ("d", "D", 48.85, 2.33),
    ("e", "E", 48.8513, 2.32), ("f", "F", 48.86, 2.34), ("a2", "A", 49.10, 2.60),
], columns=["stop_id", "name", "lat", "lon"])


def trip(trip_id, route, stops_times):
    return [(trip_id, route, s, i, t, t) for i, (s, t) in enumerate(stops_times)]


TT = pd.DataFrame(
    trip("t1", "L1", [("a", H + 300), ("b", H + 600), ("c", H + 900)])
    + trip("t2", "L2", [("c", H + 1200), ("d", H + 1500)])            # 5 min après l'arrivée à C
    + trip("t3", "L3", [("e", H + 1200), ("f", H + 1500)])            # E : à pied depuis C
    + trip("t4", "L4", [("a", H + 400), ("d", H + 3000)])             # direct mais lent
    + trip("t5", "L9", [("a2", H + 100), ("d", H + 200)]),            # depuis l'homonyme lointain : ignoré
    columns=["trip_id", "route_id", "stop_id", "stop_sequence", "arrival_s", "departure_s"],
)
NET = Network.build(TT, STOPS)


def rides(legs):
    return [leg.get("route_id") or "walk" for leg in legs]


def test_pareto_front_direct_and_with_transfer():
    options = plan(NET, "A", "D", H)
    assert [rides(o) for o in options] == [["L1", "L2"], ["L4"]]  # la correspondance arrive plus tôt
    first = options[0]
    assert first[0]["departure_s"] == H + 300 and first[-1]["arrival_s"] == H + 1500
    assert (first[0]["seq_from"], first[0]["seq_to"]) == (0, 2)


def test_homonym_far_away_is_not_used():
    assert all("L9" not in rides(o) for o in plan(NET, "A", "D", H))
    assert NET.station("A") == [NET.stop_ids.index("a")]


def test_walking_transfer_between_nearby_stations():
    options = plan(NET, "A", "F", H)
    assert rides(options[0]) == ["L1", "walk", "L3"]
    walk = options[0][1]
    assert walk["stops"][0]["name"] == "C" and walk["stops"][1]["name"] == "E" and walk["walk_s"] >= 60


def test_departure_time_is_respected():
    assert rides(plan(NET, "A", "D", H + 350)[0]) == ["L4"]  # la course t1 de 8h05 est partie
    assert plan(NET, "A", "D", H + 3600) == []


def test_from_an_address_walks_to_the_nearest_stop():
    home = NET.point_place(48.8505, 2.2995, "12 rue X")          # ≈ 80 m de A
    options = plan(NET, home, "D", H)
    first = options[0]
    assert rides(first) == ["walk", "L1", "L2"]
    assert first[0]["stops"][0]["name"] == "12 rue X" and first[0]["stops"][1]["name"] == "A"
    assert first[0]["arrival_s"] <= first[1]["departure_s"]


def test_to_an_address_ends_with_a_walk():
    options = plan(NET, "A", NET.point_place(48.8506, 2.3305, "Bureau"), H)
    assert rides(options[0])[-1] == "walk" and options[0][-1]["stops"][-1]["name"] == "Bureau"


def test_bike_access_reaches_stops_beyond_walking_range():
    far = (48.85, 2.2725)                                         # ≈ 2 km à l'ouest de A
    bike = NET.point_place(*far, "Maison", "bike")
    assert NET.stop_ids.index("a") in bike.stops and NET.point_place(*far, "Maison").stops.keys() != bike.stops.keys()
    options = plan(NET, bike, "D", H - 1200)
    assert all(o[0]["mode"] == "bike" for o in options)
    # le plus rapide : pédaler jusqu'à C (20 min) pour la ligne L2, plutôt que jusqu'à A pour L4
    assert rides(options[0]) == ["walk", "L2"] and options[0][0]["stops"][1]["name"] == "C"
    assert options[1][0]["stops"][1]["name"] == "A" and 600 < options[1][0]["walk_s"] < 900


def test_arrive_by_leaves_as_late_as_possible():
    options = plan(NET, "A", "D", H + 1600, arrive_by=True)
    assert options and all(o[-1]["arrival_s"] <= H + 1600 for o in options)
    assert rides(options[0]) == ["L1", "L2"]
    assert plan(NET, "A", "D", H + 1400, arrive_by=True) == []   # rien n'arrive avant 8h23
