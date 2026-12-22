from datetime import datetime, timedelta

from app.models import Severity
from app.nodes.alerts import AlertManager
from app.nodes.rules import AlertCandidate

T0 = datetime.fromisoformat("2026-12-22T22:55+05:30")


def cand(severity=Severity.medium, visit_no=1, frame_id="f1", rule_id="person_loitering", entity_id="person_1"):
    return AlertCandidate(rule_id=rule_id, severity=severity, message="Person loitering at main gate",
                          entity_id=entity_id, zone="main_gate", visit_no=visit_no, frame_ids=[frame_id])


def at(minutes):
    return T0 + timedelta(minutes=minutes)


def test_t6_dedup_is_visit_keyed():
    m = AlertManager(re_notify_min=60)
    for i in range(60):
        m.handle(cand(frame_id=f"f{i}"), at(i / 2))
    [a] = m.alerts
    assert a.occurrences == 60
    assert a.frame_ids == [f"f{i}" for i in range(10, 60)]  # capped at 50, newest kept
    assert a.suggested_action == "Verify person at main gate"
    m.handle(cand(visit_no=2), at(31))
    assert len(m.alerts) == 2


def test_t7_escalation_emits_update():
    m = AlertManager(re_notify_min=60)
    assert [k for k, _ in m.handle(cand(), at(0))] == ["alert"]
    assert m.handle(cand(), at(1)) == []
    [(kind, a)] = m.handle(cand(Severity.high), at(5))
    assert (kind, a.severity, a.last_notified_ts) == ("alert_update", Severity.high, at(5))
    assert m.handle(cand(Severity.medium), at(6)) == []  # never downgrades
    assert m.alerts[0].severity == Severity.high


def test_re_notify_after_re_notify_min_since_last_notification():
    m = AlertManager(re_notify_min=60)
    m.handle(cand(), at(0))
    m.handle(cand(Severity.high), at(5))
    assert m.handle(cand(Severity.high), at(64)) == []
    [(kind, a)] = m.handle(cand(Severity.high), at(65))
    assert (kind, a.last_notified_ts, a.occurrences) == ("alert_update", at(65), 4)


def test_telemetry_alert_resolves_and_reopens_as_new_row():
    m = AlertManager(re_notify_min=60)
    low = AlertCandidate(rule_id="low_battery", severity=Severity.high, message="Drone battery low", zone="garage")
    m.condition("low_battery", low, at(0))
    m.condition("low_battery", low.model_copy(update={"zone": "main_gate"}), at(1))  # zone is not in the key
    [(kind, a)] = m.condition("low_battery", None, at(2))
    assert (kind, a.status, a.occurrences, a.zone) == ("resolved", "resolved", 2, "garage")
    assert m.condition("low_battery", None, at(3)) == []
    m.condition("low_battery", low, at(4))
    assert [a.status for a in m.alerts] == ["resolved", "new"]
