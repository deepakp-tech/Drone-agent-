from pathlib import Path

from app.models import Frame, TelemetryReading
from app.nodes.fusion import fuse
from app.sources import read_scenario

SCENARIO = Path(__file__).resolve().parent.parent / "data" / "scenario.json"
TS = "2026-12-22T12:00:00+05:30"


def frame(ts=TS):
    return Frame(frame_id="f1", ts=ts, description="x")


def reading(ts, zone="garage"):
    return TelemetryReading(ts=ts, zone=zone, altitude=40, battery=90, state="patrolling")


def test_latest_reading_at_or_before_frame_is_used():
    f = fuse(frame(), reading("2026-12-22T11:59:00+05:30", "main_gate"), max_age_s=120)
    assert (f.drone_zone, f.altitude, f.battery, f.telemetry_stale) == ("main_gate", 40, 90, False)
    assert fuse(frame(), reading(TS), max_age_s=120).telemetry_stale is False  # tie counts


def test_future_reading_never_used():
    f = fuse(frame(), reading("2026-12-22T12:00:01+05:30"), max_age_s=120)
    assert f.drone_zone is None and f.telemetry_stale


def test_stale_strictly_above_max_age():
    assert not fuse(frame(), reading("2026-12-22T11:58:00+05:30"), max_age_s=120).telemetry_stale
    stale = fuse(frame(), reading("2026-12-22T11:57:59+05:30", "main_gate"), max_age_s=120)
    assert stale.telemetry_stale and stale.drone_zone == "main_gate"  # stale zone still usable


def test_no_telemetry_is_stale():
    f = fuse(frame(), None, max_age_s=120)
    assert f.telemetry_stale and f.drone_zone is None


def test_scenario_only_link_loss_frames_stale():
    events, _ = read_scenario(SCENARIO)
    latest, stale = None, []
    for e in events:
        if isinstance(e, TelemetryReading):
            latest = e
        elif fuse(e, latest, max_age_s=120).telemetry_stale:
            stale.append(e.frame_id)
    assert stale == ["f017", "f018", "f019"]
