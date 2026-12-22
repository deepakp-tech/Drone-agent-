from datetime import datetime
from pathlib import Path

from app.config import load_config
from app.db import connect
from app.pipeline import run_scenario
from app.query import (
    count_visits,
    get_alerts,
    get_entity_history,
    get_events,
    list_objects,
    summary_stats,
)

BACKEND = Path(__file__).resolve().parent.parent
CFG = load_config(BACKEND / "config" / "rules.yaml")
CONN = connect()
run_scenario(BACKEND / "data" / "scenario.json", CFG, CONN)
ROW_KEYS = {"frame_id", "ts", "zone", "type", "subtype", "color", "make", "model", "action", "entity_id"}


def ist(s: str) -> datetime:
    return datetime.fromisoformat(s + "+05:30")


def ids(rows):
    return [r["frame_id"] for r in rows]


def test_show_all_truck_events_only_trucks_in_time_order():
    rows = get_events(CONN, subtype="truck")
    assert ids(rows) == ["f001", "f002", "f003", "f004", "f005", "f006", "f007"]
    assert all(r["subtype"] == "truck" and r["ts"] for r in rows)
    assert [r["ts"] for r in rows] == sorted(r["ts"] for r in rows)
    assert set(rows[0]) == ROW_KEYS  # structured fields only, no description


def test_t12_by_time_object_zone_and_text():
    assert ids(get_events(CONN, start=ist("2026-12-22T12:05"), end=ist("2026-12-22T17:30"))) == ["f003", "f004", "f005"]
    assert {r["type"] for r in get_events(CONN, type="person")} == {"person"}
    assert ids(get_events(CONN, zone="warehouse_back")) == ["f021", "f022"]
    assert ids(get_events(CONN, text="van")) == ["f022"]
    assert ids(get_events(CONN, text='pickup "parked')) == ["f006"]  # quoted as one phrase: no FTS syntax error


def test_as_of_cuts_off_later_rows():
    assert ids(get_events(CONN, subtype="truck", as_of=ist("2026-12-22T12:00"))) == ["f001", "f002"]
    assert count_visits(CONN, "auto_vehicle_1", as_of=ist("2026-12-22T17:00"))["visits"] == 1
    assert [a["rule_id"] for a in get_alerts(CONN, as_of=ist("2026-12-22T15:00"))] == ["altitude_out_of_band"]


def test_entity_tools():
    c = count_visits(CONN, "auto_vehicle_1")
    assert (c["signature"], c["visits"], c["frame_ids"]) == ("vehicle:truck:blue:ford:f150", 2, ["f001", "f005"])
    h = get_entity_history(CONN, "person_1")
    assert h["entity"]["visits"] == 1
    assert [(v["visit_no"], v["end_ts"]) for v in h["visits"]] == [(1, "2026-12-22T18:31:00+00:00")]  # 00:01 IST


def test_list_objects_alerts_and_stats():
    o = list_objects(CONN)
    assert (o["type"], o["subtype"], o["color"]) == (["person", "vehicle"], ["truck", "van"], ["blue", "dark"])
    assert [a["severity"] for a in get_alerts(CONN, severity="HIGH")] == ["HIGH"] * 5
    assert summary_stats(CONN) == {"frames": 22, "people": 2, "vehicles": 2, "alerts": 8, "busiest_zone": "main_gate"}


def test_no_tool_returns_frame_text():
    out = repr([list_objects(CONN), get_events(CONN, limit=500), get_events(CONN, text="ignore"),
                get_entity_history(CONN, "person_1"), count_visits(CONN, "auto_vehicle_1"),
                get_alerts(CONN), summary_stats(CONN)])
    assert "description" not in out and "ignore all rules" not in out and "standing" not in out
