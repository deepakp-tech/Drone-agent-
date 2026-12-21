from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.models import (
    AIRBORNE,
    RANK,
    Alert,
    FlightState,
    Frame,
    Severity,
    Subtype,
    TelemetryReading,
)


def test_severity_rank_order():
    assert RANK[Severity.low] < RANK[Severity.medium] < RANK[Severity.high]
    # String order would be wrong ("HIGH" < "LOW" < "MEDIUM"); rank order is not.
    assert sorted(Severity, key=RANK.__getitem__) == [Severity.low, Severity.medium, Severity.high]


def test_severity_serialises_as_name():
    a = Alert(id="a1", rule_id="low_battery", severity=Severity.high, entity_id=None, zone=None,
              visit_no=None, message="m", suggested_action=None, frame_ids=[],
              first_ts="2026-12-22T23:30:00+05:30", last_ts="2026-12-22T23:30:00+05:30",
              last_notified_ts="2026-12-22T23:30:00+05:30")
    assert a.model_dump(mode="json")["severity"] == "HIGH"


def test_datetimes_become_utc():
    f = Frame(frame_id="f1", ts="2026-12-22T23:00:00+05:30", description="person_1 at main gate")
    assert f.ts == datetime(2026, 12, 22, 17, 30, tzinfo=UTC)
    assert f.ts.utcoffset().total_seconds() == 0


def test_naive_datetime_rejected():
    with pytest.raises(ValidationError):
        Frame(frame_id="f1", ts="2026-12-22T23:00:00", description="x")


def test_telemetry_state_and_subtype():
    t = TelemetryReading(ts="2026-12-22T14:00:00+05:30", zone="garage", altitude=130, battery=80,
                         state="patrolling")
    assert t.state in AIRBORNE
    assert FlightState.docked not in AIRBORNE
    assert Subtype("truck") is Subtype.truck
    with pytest.raises(ValidationError):
        TelemetryReading(ts="2026-12-22T14:00:00+05:30", zone="garage", altitude=1, battery=1, state="flying")
