import io
import zipfile
from datetime import date

import pandas as pd

from idf_pipelines import gtfs, weather

FILES = {
    "routes.txt": "route_id,agency_id,route_short_name,route_long_name,route_type,route_color\n"
                  "IDFM:C01742,A,A,RER A,2,E3051C\nIDFM:C01371,R,1,Métro 1,1,FFCD00\nIDFM:C99999,B,99,Bus 99,3,000000\n",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station\n"
                 "S1,La Défense,48.89,2.23,0,\nS2,Étoile,48.87,2.29,0,\nS3,Auber,48.87,2.33,0,\n",
    "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
                    "WEEK,1,1,1,1,1,0,0,20261201,20261231\nWKND,0,0,0,0,0,1,1,20261201,20261231\n",
    "calendar_dates.txt": "service_id,date,exception_type\nWKND,20261221,1\nWEEK,20261225,2\n",
    "trips.txt": "route_id,service_id,trip_id,trip_headsign,direction_id\n"
                 "IDFM:C01742,WEEK,T1,Est,0\nIDFM:C01742,WEEK,T2,Est,0\nIDFM:C01742,WKND,T3,Ouest,1\n"
                 "IDFM:C99999,WEEK,T9,Bus,0\n",
    "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
                      "T1,10:00:00,10:00:30,S1,1\nT1,10:04:00,10:04:30,S2,2\nT1,10:08:00,10:08:30,S3,3\n"
                      "T2,10:10:00,10:10:30,S1,1\nT2,10:14:00,10:14:30,S2,2\n"
                      "T3,24:10:00,24:10:30,S3,1\nT9,10:00:00,10:00:00,S1,1\nT9,,,S2,2\nT9,10:09:00,,S3,3\n",
}


def mini_gtfs() -> zipfile.ZipFile:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in FILES.items():
            zf.writestr(name, content)
    buf.seek(0)
    return zipfile.ZipFile(buf)


def test_lines_include_buses_unless_restricted():
    df = gtfs.lines(mini_gtfs())
    assert dict(zip(df["line_ref"], df["mode"], strict=True)) == {"C01742": "rail", "C01371": "metro", "C99999": "bus"}
    structuring = gtfs.lines(mini_gtfs(), gtfs.STRUCTURING_ROUTE_TYPES)
    assert set(structuring["line_ref"]) == {"C01742", "C01371"}


def test_timetable_chunks_are_streamed_and_complete():
    zf = mini_gtfs()
    chunks = list(gtfs.timetable_chunks(zf, date(2026, 12, 21), {"IDFM:C01742", "IDFM:C99999"}, chunksize=2))
    assert len(chunks) > 1  # écrit morceau par morceau
    assert {t for c in chunks for t in c["trip_id"]} == {"T1", "T2", "T3", "T9"}
    bus = [c[c["trip_id"] == "T9"] for c in chunks]
    bus = pd.concat(bus)
    assert list(bus["stop_id"]) == ["S1", "S3"]  # arrêt sans horaire écarté
    assert bus.loc[bus["stop_id"] == "S3", "departure_s"].iloc[0] == 10 * 3600 + 540  # départ repris de l'arrivée


def test_active_services_apply_exceptions():
    zf = mini_gtfs()
    assert gtfs.active_services(zf, date(2026, 12, 21)) == {"WEEK", "WKND"}  # lundi + exception ajoutée
    assert gtfs.active_services(zf, date(2026, 12, 25)) == set()  # vendredi retiré par exception
    assert gtfs.active_services(zf, date(2026, 12, 26)) == {"WKND"}


def test_timetable_filters_routes_and_handles_after_midnight():
    zf = mini_gtfs()
    tt = gtfs.timetable(zf, date(2026, 12, 21), {"IDFM:C01742"}, chunksize=2)
    assert set(tt["trip_id"]) == {"T1", "T2", "T3"}
    assert tt.loc[tt["trip_id"] == "T3", "arrival_s"].iloc[0] == 24 * 3600 + 600


def test_line_paths_use_longest_trip_and_measured_times():
    zf = mini_gtfs()
    day = date(2026, 12, 21)
    paths = gtfs.line_paths(gtfs.timetable(zf, day, {"IDFM:C01742"}), gtfs.stops(zf), gtfs.lines(zf))
    (p,) = paths
    assert [s["name"] for s in p["stops"]] == ["La Défense", "Étoile", "Auber"]
    assert p["run_s"] == 240 and p["headway_s"] == 600


def test_weather_frame():
    df = weather.to_frame("orly", {"hourly": {"time": ["2026-12-21T08:00"], "precipitation": [1.2],
                                              "temperature_2m": [4.0]}})
    assert list(df.columns[:2]) == ["zone", "time"] and df["precipitation"].iloc[0] == 1.2


def test_display_names():
    assert gtfs.display_name("metro", "14") == "Métro 14"
    assert gtfs.display_name("rail", "B") == "RER B"
    assert gtfs.display_name("rail", "H") == "Train H"
    assert gtfs.display_name("tram", "T7") == "Tram T7"
    assert gtfs.display_name("tram", "ORLYVAL") == "ORLYVAL"
    assert gtfs.display_name("bus", "91") == "Bus 91"
