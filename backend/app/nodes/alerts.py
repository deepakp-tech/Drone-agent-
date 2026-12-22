"""Alert manager: visit-keyed dedup, escalation by rank, re-notify, resolve (FR-11, FR-12, ARCH §6.6)."""

from datetime import datetime, timedelta

from app.models import RANK, Alert
from app.nodes.rules import AlertCandidate
from app.render import zone_name

Event = tuple[str, Alert]  # kind: alert | alert_update | resolved

ACTIONS = {  # fixed suggested_action per rule; Triage (T07) may refine it
    "person_loitering": "Verify person at {zone}",
    "after_hours_presence": "Check {zone} now",
    "repeat_vehicle_entry": "Review the vehicle's visits",
    "unknown_vehicle_restricted": "Identify vehicle at {zone}",
    "low_battery": "Return drone to dock",
    "altitude_out_of_band": "Bring drone back into altitude band",
    "telemetry_gap": "Check drone link",
}


DRONE_ACTIONS = {  # what the drone itself does (display only; the drone is never flown by this agent)
    "person_loitering": "Hold over {zone} and record",
    "after_hours_presence": "Hold over {zone}, spotlight on, record",
    "repeat_vehicle_entry": "Capture plate on next pass",
    "unknown_vehicle_restricted": "Hold over {zone} and capture plate",
    "low_battery": "Return to dock for battery swap",
    "altitude_out_of_band": "Return to patrol altitude band",
    "telemetry_gap": "Fly last-known route home on link loss",
}


class AlertManager:
    def __init__(self, re_notify_min: float):
        self.re_notify = timedelta(minutes=re_notify_min)
        self.alerts: list[Alert] = []  # every row, in creation order
        self.open: dict[tuple, Alert] = {}

    def handle(self, c: AlertCandidate, now: datetime) -> list[Event]:
        # Telemetry alerts belong to the drone: zone is display only, not part of the key.
        key = (c.rule_id, c.entity_id, c.zone, c.visit_no) if c.entity_id else (c.rule_id, None, None, None)
        a = self.open.get(key)
        if a is None:
            a = Alert(id=f"a{len(self.alerts) + 1:03d}", rule_id=c.rule_id, severity=c.severity,
                      entity_id=c.entity_id, zone=c.zone, visit_no=c.visit_no, message=c.message,
                      suggested_action=ACTIONS[c.rule_id].format(zone=zone_name(c.zone)),
                      frame_ids=c.frame_ids[-50:], first_ts=now, last_ts=now, last_notified_ts=now,
                      unverified=c.unverified)
            self.alerts.append(a)
            self.open[key] = a
            return [("alert", a.model_copy(deep=True))]
        a.last_ts, a.occurrences = now, a.occurrences + 1
        a.frame_ids = (a.frame_ids + c.frame_ids)[-50:]
        if RANK[c.severity] > RANK[a.severity]:
            a.severity = c.severity
        elif now - a.last_notified_ts < self.re_notify:
            return []  # silently collapsed
        a.last_notified_ts = now
        return [("alert_update", a.model_copy(deep=True))]

    def condition(self, rule_id: str, c: AlertCandidate | None, now: datetime) -> list[Event]:
        """Telemetry rules: a candidate while the condition holds; None resolves the open alert."""
        if c is not None:
            return self.handle(c, now)
        a = self.open.pop((rule_id, None, None, None), None)
        if a is None:
            return []
        a.status = "resolved"
        return [("resolved", a.model_copy(deep=True))]
