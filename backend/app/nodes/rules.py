"""Security rules on frames, safety rules on telemetry (FR-10, FR-13, ARCH §6.5). Rules decide alerts."""

from collections.abc import Iterable
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from app.config import Config
from app.models import (
    AIRBORNE,
    Detection,
    EntityState,
    ObjType,
    Severity,
    TelemetryReading,
)
from app.nodes.tracker import VisitRecord
from app.render import describe, zone_name


class AlertCandidate(BaseModel):
    rule_id: str
    severity: Severity
    message: str  # deterministic template; Triage (T07) may rewrite it on the alert, never here
    entity_id: str | None = None  # None for telemetry rules
    zone: str | None = None
    visit_no: int | None = None
    frame_ids: list[str] = []
    unverified: bool = False


def is_night(ts: datetime, cfg: Config) -> bool:
    t, n = ts.astimezone(ZoneInfo(cfg.property.timezone)).time(), cfg.property.night_hours
    return (t >= n.start or t < n.end) if n.start > n.end else n.start <= t < n.end


def ops_day_start(ts: datetime, cfg: Config) -> datetime:
    """The local ops_day_start (05:00) that begins the ops day containing ts."""
    local = ts.astimezone(ZoneInfo(cfg.property.timezone))
    start = datetime.combine(local.date(), cfg.property.ops_day_start, local.tzinfo)
    return start - timedelta(days=1) if local < start else start


def frame_rules(frame_id: str, ts: datetime, d: Detection, e: EntityState, visits: Iterable[VisitRecord],
                cfg: Config) -> list[AlertCandidate]:
    r, zone = cfg.rules, d.zone
    restricted = zone in cfg.zones and cfg.zones[zone].restricted
    what, where = describe(e.signature), zone_name(zone)
    out: list[AlertCandidate] = []

    def add(rule_id: str, severity: Severity, message: str) -> None:
        out.append(AlertCandidate(rule_id=rule_id, severity=severity, message=message, entity_id=e.entity_id,
                                  zone=zone, visit_no=e.visits, frame_ids=[frame_id],
                                  unverified=d.confidence < cfg.perception.unverified_below))

    lo = r.person_loitering
    if lo.enabled and e.type == ObjType.person and e.dwell_s >= lo.dwell_min * 60:
        add("person_loitering", lo.severity_night if is_night(ts, cfg) else lo.severity_day,
            f"{what} loitering at {where}")
    ah = r.after_hours_presence
    if ah.enabled and e.type in (ObjType.person, ObjType.vehicle) and restricted and is_night(ts, cfg):
        add("after_hours_presence", ah.severity, f"{what} at {where} after hours")
    if e.type != ObjType.vehicle:
        return out
    rv, uv = r.repeat_vehicle_entry, r.unknown_vehicle_restricted
    start = ops_day_start(ts, cfg)
    n = sum(v.entity_id == e.entity_id and v.start_ts >= start for v in visits)
    if rv.enabled and n >= rv.visits and e.visit_started == ts:  # on the entry frame only
        add("repeat_vehicle_entry", rv.severity, f"{what} entered {n} times today")
    if uv.enabled and restricted and e.signature not in uv.allow_list:  # exact match: unidentified = unknown
        add("unknown_vehicle_restricted", uv.severity, f"Unknown {what[0].lower()}{what[1:]} at {where}")
    return out


def safety_rules(t: TelemetryReading, cfg: Config) -> dict[str, AlertCandidate | None]:
    """Condition per rule: a candidate while it holds, None once it clears. Gated on airborne."""
    lb, alt = cfg.rules.low_battery, cfg.rules.altitude_out_of_band
    air = t.state in AIRBORNE
    low = lb.enabled and air and t.battery < lb.below
    out_of_band = alt.enabled and air and not alt.min_m <= t.altitude <= alt.max_m
    return {
        "low_battery": AlertCandidate(rule_id="low_battery", severity=lb.severity, message="Drone battery low",
                                      zone=t.zone) if low else None,
        "altitude_out_of_band": AlertCandidate(rule_id="altitude_out_of_band", severity=alt.severity,
                                               message="Drone altitude out of band", zone=t.zone)
        if out_of_band else None,
    }


def gap_rule(now: datetime, latest: TelemetryReading | None, cfg: Config) -> AlertCandidate | None:
    g = cfg.rules.telemetry_gap
    if not g.enabled or latest is None or (now - latest.ts).total_seconds() <= g.gap_s:  # strict >
        return None
    return AlertCandidate(rule_id="telemetry_gap", severity=g.severity, message="Drone telemetry lost",
                          zone=latest.zone)
