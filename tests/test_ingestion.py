from prim import classify, parse_disruptions_bulk, parse_estimated_timetable, parse_general_message
from reference import LINES
from simulator import Simulator, is_rush

T0 = 1_766_300_400_000  # 21/12/2025 07:00 UTC (08:00 à Paris, heure de pointe)
HOUR = 3_600_000


def run(sim: Simulator, start: int, seconds: int, step: int = 5) -> list[dict]:
    events = []
    for t in range(0, seconds + 1, step):
        events += sim.advance(start + t * 1000)
    return events


def test_rush_hours():
    assert is_rush(T0)  # 08:00 Paris
    assert not is_rush(T0 + 5 * HOUR)  # 13:00 Paris


def test_simulator_is_deterministic_with_seed():
    a = run(Simulator(seed=42), T0, 1800)
    b = run(Simulator(seed=42), T0, 1800)
    assert a == b and len(a) > 100


def test_passages_are_unique_and_ordered_along_trip():
    events = [e for e in run(Simulator(seed=1), T0, 3600) if e["type"] == "passage"]
    ids = [e["event_id"] for e in events]
    assert len(ids) == len(set(ids)), "un passage ne doit être émis qu'une fois"
    by_trip: dict[str, list[int]] = {}
    for e in events:
        by_trip.setdefault(e["trip_id"], []).append(e["scheduled_time"])
    assert all(times == sorted(times) for times in by_trip.values())


def test_every_line_and_direction_is_served():
    events = [e for e in run(Simulator(seed=3), T0, 3600) if e["type"] == "passage"]
    served = {(e["line_ref"], e["direction"]) for e in events}
    assert served == {(line.line_ref, d) for line in LINES for d in (0, 1)}


def test_delay_matches_times():
    for e in run(Simulator(seed=5), T0, 1200):
        if e["type"] == "passage":
            assert abs((e["expected_time"] - e["scheduled_time"]) / 1000 - e["delay_s"]) <= 1


def test_rain_increases_delays():
    def mean_delay(rain):
        ev = [e["delay_s"] for e in run(Simulator(seed=9, rain_mm=rain, disruption_rate=0), T0, 3600)
              if e["type"] == "passage"]
        return sum(ev) / len(ev)

    assert mean_delay(8.0) > mean_delay(0.0) + 30


def test_disruptions_lifecycle():
    events = [e for e in run(Simulator(seed=11, disruption_rate=0.01, planned_rate=0.002), T0, 12 * 3600, step=20)
              if e["type"] == "disruption"]
    by_status = {s: {e["disruption_id"] for e in events if e["status"] == s} for s in ("announced", "open", "closed")}
    assert by_status["closed"] <= by_status["open"]
    assert by_status["announced"], "des perturbations prévues doivent être annoncées"
    planned = {e["disruption_id"] for e in events if e["planned"]}
    assert planned <= by_status["announced"], "une perturbation prévue est toujours annoncée avant d'ouvrir"
    assert {e["category"] for e in events} >= {"travaux", "greve"}


def _line_delays(sim, line_ref, seconds=1800):
    return [e for e in run(sim, T0, seconds) if e["type"] == "passage" and e["line_ref"] == line_ref]


def _with(category, **kw):
    sim = Simulator(seed=21, disruption_rate=0, planned_rate=0)
    sim.advance(T0)
    dis, _ = sim.add_disruption(LINES[0].line_ref, category, T0, **kw)
    dis.end_ms = T0 + 10 * HOUR
    return sim


def test_accident_interrupts_segment_and_delays_trips():
    line = LINES[0]
    base = _line_delays(Simulator(seed=21, disruption_rate=0, planned_rate=0), line.line_ref)
    hit = _line_delays(_with("accident_personne", stop_from=3, stop_to=5), line.line_ref)
    skipped = {e["stop_id"] for e in hit if e["status"] == "skipped"}
    assert skipped == {line.stops[i].stop_id for i in (3, 4, 5)}
    assert all(e["disruption_id"] for e in hit if e["status"] == "skipped")
    mean = lambda ev: sum(e["delay_s"] for e in ev) / len(ev)  # noqa: E731
    assert mean(hit) > mean(base) + 60


def test_strike_reduces_number_of_trains():
    line = LINES[0]
    base = {e["trip_id"] for e in _line_delays(Simulator(seed=21, disruption_rate=0, planned_rate=0), line.line_ref,
                                                 7200)}
    strike = {e["trip_id"] for e in _line_delays(_with("greve"), line.line_ref, 7200)}
    assert len(strike) < 0.8 * len(base)


def test_demonstration_closes_stations_only():
    line = LINES[0]
    ev = _line_delays(_with("manifestation", stop_from=2, stop_to=2), line.line_ref)
    assert {e["stop_id"] for e in ev if e["status"] == "skipped"} == {line.stops[2].stop_id}


def test_planned_works_are_announced_before_start():
    sim = Simulator(seed=4, disruption_rate=0, planned_rate=0)
    sim.advance(T0)
    dis, announce = sim.add_disruption(LINES[1].line_ref, "travaux", T0, start_in_s=3600)
    assert announce["status"] == "announced" and announce["planned"] and announce["effect"] == "interrupted"
    events = run(sim, T0, 2 * 3600, step=30)
    opened = [e for e in events if e["type"] == "disruption" and e["status"] == "open"]
    assert opened and opened[0]["event_time"] >= dis.start_ms


# --- Adaptateur PRIM (SIRI Lite) -------------------------------------------------------------------

ET_SAMPLE = {"Siri": {"ServiceDelivery": {"EstimatedTimetableDelivery": [{"EstimatedJourneyVersionFrame": [{
    "EstimatedVehicleJourney": [{
        "LineRef": {"value": "STIF:Line::C01742:"},
        "DatedVehicleJourneyRef": {"value": "RATP:VehicleJourney::RA_123"},
        "DestinationName": [{"value": "Marne-la-Vallée Chessy"}],
        "DirectionRef": {"value": "A"},
        "EstimatedCalls": {"EstimatedCall": [
            {"StopPointRef": {"value": "STIF:StopPoint:Q:473921:"}, "StopPointName": [{"value": "Auber"}],
             "AimedDepartureTime": "2026-12-21T08:00:00.000Z", "ExpectedDepartureTime": "2026-12-21T08:03:30.000Z"},
            {"StopPointRef": {"value": "STIF:StopPoint:Q:474151:"},
             "AimedArrivalTime": "2026-12-21T08:02:00.000Z"},  # pas d'heure prévue : ignoré
        ]},
    }]}]}]}}}

GM_SAMPLE = {"Siri": {"ServiceDelivery": {"GeneralMessageDelivery": [{"InfoMessage": [{
    "InfoMessageIdentifier": {"value": "MSG-1"},
    "InfoChannelRef": {"value": "Perturbation"},
    "RecordedAtTime": "2026-12-21T07:50:00Z",
    "ValidUntilTime": "2026-12-21T09:00:00Z",
    "Content": {"LineRef": [{"value": "STIF:Line::C01742:"}],
                "Message": [{"MessageText": {"value": "Trafic perturbé entre Auber et Nation"}}]},
}]}]}}}


def test_parse_estimated_timetable():
    events = parse_estimated_timetable(ET_SAMPLE, T0, {"C01742": "RER A"})
    assert len(events) == 1
    e = events[0]
    assert e["line_ref"] == "C01742" and e["line_name"] == "RER A"
    assert e["delay_s"] == 210 and e["stop_name"] == "Auber" and e["source"] == "prim"


def test_parse_general_message():
    (e,) = parse_general_message(GM_SAMPLE, T0)
    assert e["line_ref"] == "C01742" and e["severity"] == "major"
    assert e["message"].startswith("Trafic perturbé") and e["end_time"] > e["start_time"]


def test_classify_prim_messages():
    assert classify("Grève : trafic très perturbé sur la ligne") == "greve"
    assert classify("Travaux de modernisation : pas de trains entre Nation et Vincennes") == "travaux"
    assert classify("Manifestation : station Concorde fermée sur ordre de la Préfecture") == "manifestation"
    assert classify("Accident de personne à Auber, trafic interrompu") == "accident_personne"
    assert classify("Chute d'arbre sur les voies") == "intemperies"
    assert classify("Match au Stade de France, forte affluence") == "evenement"
    assert classify("Rien de particulier") == "information"


def test_sink_routes_flink_outputs_by_topic():
    import sink_timescale as st

    assert st.kind("transit.line_status", {"line_ref": "C01371"}) == "line_status"
    assert st.kind("transit.stop_alerts", {"line_ref": "C01371"}) == "stop_alert"
    assert st.kind("transit.passages", {"type": "passage"}) == "passage"


def test_unplanned_causes_have_realistic_frequencies():
    sim = Simulator(seed=8, disruption_rate=0.02, planned_rate=0)
    cats = [e["category"] for e in run(sim, T0, 6 * 3600, step=30) if e["type"] == "disruption"]
    assert cats.count("incident_voyageur") > cats.count("accident_personne")


def test_ids_stay_unique_across_simulator_restarts():
    first = [e for e in run(Simulator(seed=1, disruption_rate=0.01), T0, 1800) if e["type"] == "passage"]
    second = [e for e in run(Simulator(seed=2, disruption_rate=0.01), T0 + 2 * HOUR, 1800) if e["type"] == "passage"]
    assert not {e["event_id"] for e in first} & {e["event_id"] for e in second}


def test_state_survives_restart():
    import json

    sim = Simulator(seed=4, disruption_rate=0, planned_rate=0)
    sim.advance(T0)
    dis, _ = sim.add_disruption(LINES[1].line_ref, "travaux", T0, start_in_s=3600)
    run(sim, T0, 600)
    state = json.loads(json.dumps(sim.export_state()))  # aller-retour JSON comme sur disque

    restarted = Simulator(seed=5, disruption_rate=0, planned_rate=0)
    clock = restarted.import_state(state)
    assert clock == T0 + 600_000 and dis.disruption_id in restarted.disruptions
    events = run(restarted, clock, 2 * 3600, step=30)
    opened = [e for e in events if e["type"] == "disruption" and e["disruption_id"] == dis.disruption_id]
    assert [e["status"] for e in opened][:1] == ["open"], "la perturbation annoncée s'ouvre après la reprise"


BULK_SAMPLE = {
    "disruptions": [
        {"id": "d1", "applicationPeriods": [{"begin": "20261222T060000", "end": "20261223T020000"}],
         "lastUpdate": "20261221T180000", "cause": "PERTURBATION", "severity": "BLOQUANTE",
         "title": "RER B : trafic interrompu", "message": "<p>Trafic interrompu entre Antony et Le Guichet&#160;: panne de signalisation.</p>"},
        {"id": "d2", "applicationPeriods": [{"begin": "20261223T231500", "end": "20261224T030000"}],
         "cause": "TRAVAUX", "severity": "PERTURBEE", "title": "RER B : travaux de nuit", "message": ""},
        {"id": "d3", "applicationPeriods": [{"begin": "20270301T000000", "end": "20270302T000000"}],
         "cause": "TRAVAUX", "severity": "PERTURBEE", "title": "lointain", "message": ""},
    ],
    "lines": [
        {"id": "line:IDFM:C01743", "shortName": "B", "impactedObjects": [{"disruptionIds": ["d1", "d2", "d3"]}]},
        {"id": "line:IDFM:C00298", "shortName": "6401", "impactedObjects": [{"disruptionIds": ["d1"]}]},
    ],
}


def test_parse_disruptions_bulk():
    from prim import _bulk_ms
    now = _bulk_ms("20261222T120000")
    events = {e["disruption_id"]: e for e in parse_disruptions_bulk(BULK_SAMPLE, now, {"C01743"})}
    assert set(events) == {"PRIM-d1-C01743", "PRIM-d2-C01743"}          # ligne non suivie et lointain ignorés
    open_, soon = events["PRIM-d1-C01743"], events["PRIM-d2-C01743"]
    assert open_["status"] == "open" and open_["severity"] == "major" and open_["effect"] == "interrupted"
    assert open_["category"] == "signalisation" and "Antony et Le Guichet : panne" in open_["message"]
    assert soon["status"] == "announced" and soon["category"] == "travaux" and soon["planned"]
    assert open_["line_name"] == "B" and open_["source"] == "prim"


def test_metro_calls_without_aimed_time_are_kept():
    payload = {"Siri": {"ServiceDelivery": {"EstimatedTimetableDelivery": [{"EstimatedJourneyVersionFrame": [{
        "EstimatedVehicleJourney": [{"LineRef": {"value": "STIF:Line::C01371:"}, "DatedVehicleJourneyRef": {"value": "v1"},
                                     "EstimatedCalls": {"EstimatedCall": [
                                         {"StopPointRef": {"value": "Q:22083"}, "ExpectedDepartureTime": "2026-12-22T23:37:15+01:00",
                                          "DepartureStatus": "ON_TIME"},
                                         {"StopPointRef": {"value": "Q:22084"}, "ExpectedDepartureTime": "2026-12-22T23:39:00+01:00",
                                          "DepartureStatus": "CANCELLED"}]}}]}]}]}}}
    a, b = parse_estimated_timetable(payload, T0, {"C01371": "Métro 1"})
    assert a["delay_s"] == 0 and a["status"] == "served" and a["line_name"] == "Métro 1"
    assert b["status"] == "skipped"
