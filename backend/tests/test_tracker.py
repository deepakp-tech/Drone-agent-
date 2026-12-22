from datetime import datetime
from pathlib import Path

from app.config import load_config
from app.fallbacks import perceive_fallback
from app.models import Detection, Frame, TelemetryReading
from app.nodes.fusion import FusedFrame, fuse
from app.nodes.tracker import Tracker
from app.sources import read_scenario

BACKEND = Path(__file__).resolve().parent.parent
CFG = load_config(BACKEND / "config" / "rules.yaml")


def ist(s: str) -> datetime:
    return datetime.fromisoformat(s + "+05:30")


def run_scenario():
    events, _ = read_scenario(BACKEND / "data" / "scenario.json")
    tracker, latest, snaps = Tracker(CFG.tracking.absent_close_min), None, {}
    for e in events:
        if isinstance(e, TelemetryReading):
            latest = e
            continue
        fused = fuse(e, latest, CFG.tracking.max_telemetry_age_s)
        tracker.update(fused, perceive_fallback(fused, CFG.zones))
        snaps[e.frame_id] = {k: v.model_copy() for k, v in tracker.entities.items()}
    return tracker, snaps


TRACKER, SNAPS = run_scenario()


def visits_of(tracker, eid):
    return [(v.start_ts, v.end_ts) for v in tracker.visits.values() if v.entity_id == eid]


def test_t1_truck_logged_correctly():
    [truck] = SNAPS["f002"].values()
    assert truck.signature == "vehicle:truck:blue:ford:f150"
    assert (truck.zone, truck.visits, truck.visit_open) == ("garage", 1, True)
    assert truck.first_seen == ist("2026-12-22T11:55")


def test_t2_truck_two_visits_with_partial_frames():
    assert list(SNAPS["f003"]) == list(SNAPS["f004"]) == ["auto_vehicle_1"]  # "blue truck", "F150 exits" merge
    truck = TRACKER.entities["auto_vehicle_1"]
    assert (truck.visits, truck.visit_open) == (2, False)
    assert visits_of(TRACKER, "auto_vehicle_1") == [
        (ist("2026-12-22T11:55"), ist("2026-12-22T12:20")),
        (ist("2026-12-22T17:30"), ist("2026-12-22T18:30")),
    ]


def test_t10_dwell_survives_gap():
    assert SNAPS["f010"]["person_1"].dwell_s == 10 * 60
    for fid in ["f015", "f016", "f017", "f018"]:  # drone away from main gate: nothing changes
        p = SNAPS[fid]["person_1"]
        assert (p.visits, p.visit_open, p.last_confirmed_ts) == (1, True, ist("2026-12-22T23:10"))
    p = SNAPS["f019"]["person_1"]
    assert p.dwell_s >= 76 * 60
    assert p.last_confirmed_ts == ist("2026-12-23T00:01")


def test_t22_person_same_visit_across_unobserved_gap():
    p = SNAPS["f019"]["person_1"]
    assert (p.visits, p.visit_started) == (1, ist("2026-12-22T22:45"))
    assert SNAPS["f020"]["person_1"].visit_open          # one empty frame: absence just began
    assert not SNAPS["f020b"]["person_1"].visit_open     # 15 min observed absence
    v = TRACKER.visits[("person_1", 1)]
    assert (v.end_ts, v.left_by, v.zones) == (ist("2026-12-23T00:01"), ist("2026-12-23T00:15"), ["main_gate"])
    assert TRACKER.entities["person_1"].visits == 1
    assert "auto_person_1" in SNAPS["f021"]              # untracked "someone" is not person_1
    assert "auto_vehicle_2" in SNAPS["f022"]             # dark van is not the F150


def step(tracker, ts, drone_zone, *dets):
    frame = Frame(frame_id=ts, ts=ist(ts), description="x")
    fused = FusedFrame(frame=frame, drone_zone=drone_zone, altitude=40, battery=90, telemetry_stale=False)
    return tracker.update(fused, list(dets))


def person(action="stand", zone="main_gate"):
    return Detection(type="person", action=action, zone=zone, confidence=0.9, track_id="person_9", source="fallback")


def truck(color=None, make=None, model=None):
    return Detection(type="vehicle", subtype="truck", color=color, make=make, model=model, zone="garage",
                     confidence=0.9, source="fallback")


def test_enter_on_open_visit_is_not_a_new_visit():
    t = Tracker(10)
    step(t, "2026-12-22T12:00", "main_gate", person("enter"))
    [p] = step(t, "2026-12-22T12:05", "main_gate", person("enter"))
    assert (p.visits, p.dwell_s) == (1, 300)


def test_frame_with_no_detections_closes_visit_after_absent_close_min():
    t = Tracker(10)
    step(t, "2026-12-22T12:00", "main_gate", person())
    step(t, "2026-12-22T12:05", "main_gate")
    step(t, "2026-12-22T12:14", "main_gate")
    assert t.entities["person_9"].visit_open              # 9 min absent
    step(t, "2026-12-22T12:15", "main_gate")
    assert not t.entities["person_9"].visit_open
    v = t.visits[("person_9", 1)]
    assert (v.end_ts, v.left_by) == (ist("2026-12-22T12:00"), ist("2026-12-22T12:05"))
    [p] = step(t, "2026-12-22T12:30", "main_gate", person())
    assert (p.visits, p.dwell_s) == (2, 0)


def test_unobserved_time_never_accumulates():
    t = Tracker(10)
    step(t, "2026-12-22T12:00", "main_gate", person())
    step(t, "2026-12-22T12:30", "garage")
    step(t, "2026-12-22T13:00", "garage")
    [p] = step(t, "2026-12-22T13:30", "main_gate", person())
    assert (p.visits, p.dwell_s) == (1, 90 * 60)


def test_seen_again_resets_absence():
    t = Tracker(10)
    step(t, "2026-12-22T12:00", "main_gate", person())
    step(t, "2026-12-22T12:05", "main_gate")
    step(t, "2026-12-22T12:10", "main_gate", person())
    step(t, "2026-12-22T12:16", "main_gate")
    step(t, "2026-12-22T12:20", "main_gate")             # 4 min since absence restarted
    assert t.entities["person_9"].visit_open


def test_wildcard_merge_fills_fields_and_ambiguous_creates_new(caplog):
    t = Tracker(10)
    step(t, "2026-12-22T12:00", "garage", truck(color="blue"))
    [a] = step(t, "2026-12-22T12:01", "garage", truck(make="ford", model="f150"))
    assert (a.entity_id, a.signature) == ("auto_vehicle_1", "vehicle:truck:blue:ford:f150")
    step(t, "2026-12-22T12:02", "garage", truck(color="red"))
    [b] = step(t, "2026-12-22T12:03", "garage", truck())  # matches blue and red
    assert b.entity_id == "auto_vehicle_3"
    assert "ambiguous" in caplog.text


def test_last_patrol_before_is_strictly_earlier_and_only_airborne():
    t = Tracker(10)
    for hhmm, zone, state in [("23:13", "main_gate", "patrolling"), ("23:14", "main_gate", "patrolling"),
                              ("23:52", "main_gate", "docked"), ("00:01", "main_gate", "patrolling")]:
        day = "23" if hhmm < "12:00" else "22"
        t.patrolled(TelemetryReading(ts=f"2026-12-{day}T{hhmm}:00+05:30", zone=zone, altitude=40, battery=90,
                                     state=state))
    at = datetime.fromisoformat("2026-12-23T00:01:00+05:30")
    assert t.last_patrol_before("main_gate", at) == datetime.fromisoformat("2026-12-22T23:14:00+05:30")
    assert t.zone_last_patrolled["main_gate"] == at
    assert t.last_patrol_before("garage", at) is None
