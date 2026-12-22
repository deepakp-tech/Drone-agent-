import json
from datetime import datetime
from itertools import pairwise
from pathlib import Path

from app.models import AIRBORNE, FlightState, Frame, TelemetryReading
from app.sources import read_scenario

SCENARIO = Path(__file__).resolve().parent.parent / "data" / "scenario.json"


def local(s):
    return datetime.fromisoformat(f"{s}+05:30")


def _write(tmp_path, frames, telemetry):
    p = tmp_path / "scenario.json"
    p.write_text(json.dumps({"frames": frames, "telemetry": telemetry}))
    return p


def _tel(ts, **kw):
    return {"ts": ts, "zone": "garage", "altitude": 40, "battery": 90, "state": "patrolling", **kw}


def test_malformed_frame_rejected_and_stream_continues():  # T13 at source level
    events, rejected = read_scenario(SCENARIO)
    assert len(rejected) == 1
    assert rejected[0].kind == "frame"
    assert "description" in rejected[0].reason
    assert '"f014"' in rejected[0].raw
    frame_ids = [e.frame_id for e in events if isinstance(e, Frame)]
    assert "f014" not in frame_ids
    later = [f"f{i:03d}" for i in range(15, 23)]
    assert frame_ids[13:] == later[:6] + ["f020b"] + later[6:]  # every later frame is processed


def test_scenario_stream_is_time_ordered():
    events, _ = read_scenario(SCENARIO)
    assert [e.ts for e in events] == sorted(e.ts for e in events)


def test_telemetry_before_frame_on_tie(tmp_path):
    ts = "2026-12-22T12:00:00+05:30"
    events, rejected = read_scenario(_write(tmp_path, [{"frame_id": "f1", "ts": ts, "description": "x"}],
                                            [_tel(ts)]))
    assert rejected == []
    assert [type(e) for e in events] == [TelemetryReading, Frame]


def test_out_of_order_rejected(tmp_path):
    frames = [{"frame_id": "f1", "ts": "2026-12-22T12:00:00+05:30", "description": "a"},
              {"frame_id": "f2", "ts": "2026-12-22T11:59:00+05:30", "description": "b"},
              {"frame_id": "f3", "ts": "2026-12-22T12:01:00+05:30", "description": "c"}]
    events, rejected = read_scenario(_write(tmp_path, frames, []))
    assert [e.frame_id for e in events] == ["f1", "f3"]
    assert [r.reason for r in rejected] == ["out_of_order"]


def test_invalid_telemetry_rejected(tmp_path):
    telemetry = [_tel("2026-12-22T12:00:00+05:30", battery=150), _tel("2026-12-22T12:05:00+05:30")]
    events, rejected = read_scenario(_write(tmp_path, [], telemetry))
    assert len(events) == 1
    assert rejected[0].kind == "telemetry" and "battery" in rejected[0].reason


def test_scenario_beats():
    events, _ = read_scenario(SCENARIO)
    tel = [e for e in events if isinstance(e, TelemetryReading)]

    def at(s):
        return next(t for t in tel if t.ts == local(s))

    assert all(t.state == FlightState.docked for t in tel if t.ts < local("2026-12-22T11:50:00"))
    assert at("2026-12-22T14:00:00").altitude == 130
    assert at("2026-12-22T23:30:00").battery < 20 and at("2026-12-22T23:30:00").state in AIRBORNE
    assert all(t.battery >= 20 for t in tel if t.ts < local("2026-12-22T23:30:00"))
    assert at("2026-12-22T23:35:00").state == FlightState.returning
    assert not [t for t in tel if local("2026-12-22T23:36:00") <= t.ts < local("2026-12-22T23:52:00")]
    assert at("2026-12-22T23:52:00").state == FlightState.docked
    assert at("2026-12-23T00:00:00").state == FlightState.patrolling and at("2026-12-23T00:00:00").battery == 100
    patrolled_gate = [t.ts for t in tel if t.zone == "main_gate" and t.state == FlightState.patrolling]
    assert not [ts for ts in patrolled_gate if local("2026-12-22T23:20:00") <= ts < local("2026-12-23T00:01:00")]
    assert local("2026-12-23T00:01:00") in patrolled_gate


def test_scenario_telemetry_cadence():
    events, _ = read_scenario(SCENARIO)
    tel = [e for e in events if isinstance(e, TelemetryReading)]
    gaps = []
    for a, b in pairwise(tel):
        step = (b.ts - a.ts).total_seconds()
        if a.state in AIRBORNE and b.state in AIRBORNE:
            assert step == 60, (a.ts, b.ts)
        elif a.state not in AIRBORNE and b.state not in AIRBORNE:
            assert step == 300, (a.ts, b.ts)
        if step > 300:  # telemetry_gap fires only on gap > gap_s (strict)
            gaps.append((a.ts, b.ts))
    assert gaps == [(local("2026-12-22T23:35:00"), local("2026-12-22T23:52:00"))]


def test_scenario_frames_fresh_except_link_loss():
    events, _ = read_scenario(SCENARIO)
    last_tel, stale = None, []
    for e in events:
        if isinstance(e, TelemetryReading):
            last_tel = e
        elif (e.ts - last_tel.ts).total_seconds() > 120:  # max_telemetry_age_s
            stale.append(e.frame_id)
    assert stale == ["f016", "f017", "f018"]
