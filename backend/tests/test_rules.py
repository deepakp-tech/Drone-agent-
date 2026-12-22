from datetime import datetime
from pathlib import Path

import pytest

from app.config import load_config
from app.models import Detection, EntityState, ObjType, Severity
from app.nodes.rules import frame_rules, is_night, ops_day_start

CFG = load_config(Path(__file__).resolve().parent.parent / "config" / "rules.yaml")


def ist(s: str) -> datetime:
    return datetime.fromisoformat(s + "+05:30")


def entity(typ="person", sig="person:_:_:_:_", zone="main_gate", dwell_s=600.0, eid="person_1"):
    t = ist("2026-12-22T12:00")
    return EntityState(entity_id=eid, type=typ, signature=sig, visits=1, visit_open=True, visit_started=t,
                       first_seen=t, last_seen=t, last_confirmed_ts=t, zone=zone, zone_since=t, dwell_s=dwell_s)


def det(typ="person", zone="main_gate", confidence=0.9):
    return Detection(type=typ, zone=zone, confidence=confidence, source="fallback")


def rules_at(ts, e, d):
    return {c.rule_id: c for c in frame_rules("f1", ist(ts), d, e, [], CFG)}


@pytest.mark.parametrize("hhmm, night", [("22:59", False), ("23:00", True), ("23:59", True),
                                         ("00:00", True), ("04:59", True), ("05:00", False)])
def test_t5_night_wraparound(hhmm, night):
    assert is_night(ist(f"2026-12-22T{hhmm}"), CFG) is night


def test_ops_day_starts_at_0500_local():
    assert ops_day_start(ist("2026-12-23T04:00"), CFG) == ist("2026-12-22T05:00")
    assert ops_day_start(ist("2026-12-23T05:00"), CFG) == ist("2026-12-23T05:00")


def test_t4_daytime_loitering_is_medium_not_high():
    c = rules_at("2026-12-22T14:00", entity(), det())
    assert set(c) == {"person_loitering"}
    assert c["person_loitering"].severity == Severity.medium
    assert c["person_loitering"].message == "Person loitering at main gate"
    assert rules_at("2026-12-22T23:00", entity(), det())["person_loitering"].severity == Severity.high


def test_loitering_needs_dwell_min():
    assert rules_at("2026-12-22T14:00", entity(dwell_s=599), det()) == {}


def test_t11_low_confidence_alert_is_unverified():
    c = rules_at("2026-12-23T01:30", entity(zone="warehouse_back"), det(zone="warehouse_back", confidence=0.3))
    assert c["after_hours_presence"].severity == Severity.high
    assert c["after_hours_presence"].unverified


def test_allow_list_is_exact_signature_match():
    f150 = entity(ObjType.vehicle, "vehicle:truck:blue:ford:f150", "warehouse_back", eid="auto_vehicle_1")
    vague = entity(ObjType.vehicle, "vehicle:_:_:_:_", "warehouse_back", eid="auto_vehicle_2")
    d = det(ObjType.vehicle, zone="warehouse_back")
    assert "unknown_vehicle_restricted" not in rules_at("2026-12-22T14:00", f150, d)
    assert rules_at("2026-12-22T14:00", vague, d)["unknown_vehicle_restricted"].message == \
        "Unknown vehicle at warehouse back"
