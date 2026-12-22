"""Entity identity, visits, dwell and observed absence (FR-7, FR-8, ARCH §6.4)."""

import logging
from datetime import datetime

from pydantic import BaseModel

from app.models import (
    AIRBORNE,
    Action,
    Detection,
    EntityState,
    TelemetryReading,
    UtcDatetime,
)
from app.nodes.fusion import FusedFrame

log = logging.getLogger(__name__)


class VisitRecord(BaseModel):
    entity_id: str
    visit_no: int
    start_ts: UtcDatetime
    end_ts: UtcDatetime | None = None  # None while open; else the last confirmed sighting
    left_by: UtcDatetime | None = None  # absence close: the entity left within (end_ts, left_by]
    zones: list[str] = []


def signature(d: Detection) -> str:
    parts = [d.type.value, d.subtype and d.subtype.value, d.color, d.make, d.model]
    return ":".join(p or "_" for p in parts)


def _compatible(a: str, b: str) -> bool:
    return all(x == y or "_" in (x, y) for x, y in zip(a.split(":"), b.split(":"), strict=True))


def _fill(a: str, b: str) -> str:
    return ":".join(y if x == "_" else x for x, y in zip(a.split(":"), b.split(":"), strict=True))


class Tracker:
    def __init__(self, absent_close_min: float):
        self.absent_close_s = absent_close_min * 60
        self.entities: dict[str, EntityState] = {}
        self.visits: dict[tuple[str, int], VisitRecord] = {}
        self.absent_since: dict[str, datetime] = {}  # start of observed absence, per entity
        # Zone coverage from telemetry, for Triage only; visits and absence stay frame-based.
        self.zone_last_patrolled: dict[str, datetime] = {}
        self.zone_prev_patrolled: dict[str, datetime] = {}

    def update(self, fused: FusedFrame, detections: list[Detection]) -> list[EntityState]:
        """One entity per detection, in order. Time is the frame's event timestamp."""
        now = fused.frame.ts
        out = [self._resolve(d, now) for d in detections]
        if fused.drone_zone:  # the frame observes the drone's zone, even with no detections
            self._absence(fused.drone_zone, {e.entity_id for e in out}, now)
        return out

    def patrolled(self, t: TelemetryReading) -> None:
        if t.state in AIRBORNE:
            if t.zone in self.zone_last_patrolled:
                self.zone_prev_patrolled[t.zone] = self.zone_last_patrolled[t.zone]
            self.zone_last_patrolled[t.zone] = t.ts

    def last_patrol_before(self, zone: str, ts: datetime) -> datetime | None:
        """Strictly before ts: telemetry at the frame's own time is processed first and must not count."""
        last = self.zone_last_patrolled.get(zone)
        return last if last and last < ts else self.zone_prev_patrolled.get(zone)

    def _resolve(self, d: Detection, now: datetime) -> EntityState:
        e = self._match(d) or self._create(d, now)
        if not e.visit_open:  # first sight or previous visit closed; `enter` on an open visit is not new
            e.visits += 1
            e.visit_open, e.visit_started, e.zone, e.zone_since = True, now, d.zone, now
            self.visits[(e.entity_id, e.visits)] = VisitRecord(entity_id=e.entity_id, visit_no=e.visits,
                                                                start_ts=now)
        if d.zone != e.zone:
            e.zone, e.zone_since = d.zone, now
        e.last_seen = e.last_confirmed_ts = now
        e.dwell_s = (now - max(e.visit_started, e.zone_since)).total_seconds()  # lower bound
        self.absent_since.pop(e.entity_id, None)
        v = self.visits[(e.entity_id, e.visits)]
        if d.zone and d.zone not in v.zones:
            v.zones.append(d.zone)
        if d.action == Action.exit:
            self._close(e, now, None)
        return e

    def _match(self, d: Detection) -> EntityState | None:
        if d.track_id:
            return self.entities.get(d.track_id)
        sig = signature(d)
        found = [e for e in self.entities.values()
                 if e.entity_id.startswith("auto_") and _compatible(e.signature, sig)]  # track ids never
        if len(found) > 1:
            log.warning("ambiguous: %s matches %s; new entity", sig, [e.entity_id for e in found])
            return None
        if found:
            found[0].signature = _fill(found[0].signature, sig)
            return found[0]
        return None

    def _create(self, d: Detection, now: datetime) -> EntityState:
        prefix = f"auto_{d.type.value}_"  # never collides with a track id
        eid = d.track_id or f"{prefix}{sum(k.startswith(prefix) for k in self.entities) + 1}"
        e = EntityState(entity_id=eid, type=d.type, signature=signature(d), visits=0, visit_open=False,
                        visit_started=now, first_seen=now, last_seen=now, last_confirmed_ts=now,
                        zone=d.zone, zone_since=now, dwell_s=0)
        self.entities[eid] = e
        return e

    def _absence(self, zone: str, seen: set[str], now: datetime) -> None:
        for e in self.entities.values():
            if e.visit_open and e.zone == zone and e.entity_id not in seen:
                since = self.absent_since.setdefault(e.entity_id, now)
                if (now - since).total_seconds() >= self.absent_close_s:
                    self._close(e, e.last_confirmed_ts, since)

    def _close(self, e: EntityState, end: datetime, left_by: datetime | None) -> None:
        e.visit_open = False
        v = self.visits[(e.entity_id, e.visits)]
        v.end_ts, v.left_by = end, left_by
