from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from app.config import load_config
from app.models import Frame, TelemetryReading
from app.pipeline import Pipeline
from app.render import render_alert
from app.sources import read_scenario

BACKEND = Path(__file__).resolve().parent.parent
CFG = load_config(BACKEND / "config" / "rules.yaml")
TZ = CFG.property.timezone


def ist(s: str) -> datetime:
    return datetime.fromisoformat(s + "+05:30")


def tel(hhmm, battery=90.0, altitude=40.0, state="patrolling", zone="garage"):
    return TelemetryReading(ts=ist(f"2026-12-22T{hhmm}"), zone=zone, altitude=altitude, battery=battery, state=state)


def frame(hhmm, description="no activity at garage", fid="f1"):
    return Frame(frame_id=fid, ts=ist(f"2026-12-22T{hhmm}"), description=description)


def run(events):
    p = Pipeline(CFG)
    return [(kind, a.rule_id, render_alert(a, e.ts, TZ)) for e in events for kind, a in p.process(e) if kind != "log"]


def test_t8_safety_rules_and_gap_from_frames_only():
    out = run([tel("10:00"), tel("10:01", altitude=130), tel("10:02", battery=15), frame("10:08"),
                  tel("10:09", battery=15)])
    assert out == [
        ("alert", "altitude_out_of_band", "[MEDIUM] Drone altitude out of band, 10:01."),
        ("alert", "low_battery", "[HIGH] Drone battery low, 10:02."),
        ("resolved", "altitude_out_of_band", "[MEDIUM] Drone altitude out of band, 10:02."),
        ("alert", "telemetry_gap", "[HIGH] Drone telemetry lost, 10:08."),  # 6 min > gap_s, seen on a frame
        ("resolved", "telemetry_gap", "[HIGH] Drone telemetry lost, 10:09."),
    ]


def test_t23_docked_or_charging_drone_raises_no_battery_or_altitude_alert():
    out = run([tel("10:00", battery=5, altitude=200, state="docked"),
                  tel("10:01", battery=5, altitude=200, state="charging")])
    assert out == []


def scenario():
    events, _ = read_scenario(BACKEND / "data" / "scenario.json")
    p = Pipeline(CFG)
    out = []
    for e in events:
        for kind, a in p.process(e):
            if kind != "log":
                out.append((kind, render_alert(a, e.ts, TZ)))
    return out, p


OUT, PIPE = scenario()

EXPECTED = [  # copied from the printed real run, checked against PRD §10
    ("alert", "[MEDIUM] Drone altitude out of band, 14:00."),
    ("resolved", "[MEDIUM] Drone altitude out of band, 14:01."),
    ("alert", "[LOW] Blue Ford F150 entered 2 times today, 17:30."),  # once, on the entry frame
    ("alert", "[MEDIUM] Person loitering at main gate, 22:55."),
    ("alert_update", "[HIGH] Person loitering at main gate, 23:00."),  # escalation at night
    ("alert", "[HIGH] Drone battery low, 23:30."),
    ("alert", "[HIGH] Drone telemetry lost, 23:41."),  # last reading 23:35
    ("resolved", "[HIGH] Drone battery low, 23:52."),  # docked: no longer airborne
    ("resolved", "[HIGH] Drone telemetry lost, 23:52."),
    ("alert_update", "[HIGH] Person loitering at main gate, 00:01."),  # re-notify, 61 min >= 60
    ("alert", "[HIGH] Person at warehouse back after hours, 01:30. (unverified)"),
    ("alert", "[HIGH] Dark van at warehouse back after hours, 02:10."),
    ("alert", "[MEDIUM] Unknown dark van at warehouse back, 02:10."),
]


def test_end_to_end_scenario_alert_lines():
    assert OUT == EXPECTED


def test_t3_midnight_loitering_one_row_escalated_and_renotified():
    [a] = [a for a in PIPE.alerts.alerts if a.rule_id == "person_loitering"]
    assert (a.entity_id, a.visit_no, a.severity, a.first_ts) == ("person_1", 1, "HIGH", ist("2026-12-22T22:55"))
    assert a.last_notified_ts == ist("2026-12-23T00:01")
    assert ("alert_update", "[HIGH] Person loitering at main gate, 00:01.") in OUT


def _contexts():
    """(local HH:MM, kind, alert, context) for every alert event of the demo scenario."""
    events, _ = read_scenario(BACKEND / "data" / "scenario.json")
    p, out = Pipeline(CFG), []
    for e in events:
        for kind, a in p.process(e):
            if kind != "log":
                hhmm = e.ts.astimezone(ZoneInfo(TZ)).strftime("%H:%M")
                out.append((hhmm, kind, a, p.context(a) if kind != "resolved" else None))
    return out


def test_alert_context_rule_detail_and_coverage():
    ctx = {(t, a.rule_id): c for t, _, a, c in _contexts() if c}
    first, renotify = ctx[("22:55", "person_loitering")], ctx[("00:01", "person_loitering")]
    assert first["rule_detail"] == "dwell 10 min >= 10 min, day hours"
    assert renotify["rule_detail"] == "dwell 76 min >= 10 min, night hours"
    assert renotify["zone_unobserved_min"] > 15  # main gate unwatched 23:20 -> 00:01
    assert first["zone_unobserved_min"] < 15
    assert ctx[("23:30", "low_battery")] == {"rule_detail": "battery 18% < 20%, drone patrolling",
                                              "zone_unobserved_min": None,  # drone rules: no zone coverage
                                              "drone_action": "Return to dock for battery swap"}
    assert ctx[("22:55", "person_loitering")]["drone_action"] == "Hold over main gate and record"
    assert "restricted" in ctx[("02:10", "unknown_vehicle_restricted")]["rule_detail"]
    assert "not on allow-list" in ctx[("02:10", "unknown_vehicle_restricted")]["rule_detail"]
    assert all(c["rule_detail"] for c in ctx.values())
