from app.modes import haversine_km, summarize, traffic_factor
from app.reliability import leg_reliability, option_reliability


def test_leg_reliability_needs_enough_history():
    assert leg_reliability({"passages": 10, "on_time_rate": 0.9, "service_rate": 1})["score"] is None
    r = leg_reliability({"passages": 200, "on_time_rate": 0.8, "service_rate": 0.95, "avg_delay_s": 42.4})
    assert r["score"] == 0.76 and r["avg_delay_s"] == 42
    assert leg_reliability(None)["score"] is None  # bus : pas d'historique


def test_option_reliability_multiplies_legs_and_flags_live_issues():
    legs = [{"reliability": leg_reliability({"passages": 100, "on_time_rate": 0.9, "service_rate": 1, "state": "perturbe"})},
            {"reliability": leg_reliability({"passages": 100, "on_time_rate": 0.8, "service_rate": 1})},
            {"reliability": leg_reliability(None)}]
    o = option_reliability(legs)
    assert o["score"] == 0.72 and o["covered_legs"] == 2
    assert o["live_score"] == round(0.72 * 0.7, 3) and o["disrupted_now"] is True


def test_modes_helpers():
    assert 3.5 < haversine_km((48.844, 2.374), (48.876, 2.325)) < 5.5
    assert traffic_factor(8) > traffic_factor(14) > traffic_factor(3)
    car = summarize("car", 10, 20, [], "osrm", 8)
    assert car["duration_min"] == round(20 * 1.6 + 5) and car["co2_g"] == 1930 and "trafic" in car["note"]
