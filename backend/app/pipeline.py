"""One event at a time: telemetry -> safety rules; frame -> fuse, perceive, track, security rules (ARCH §4)."""

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from app import db
from app.clock import SimClock
from app.config import Config
from app.llm import LLM
from app.models import Alert, Frame, TelemetryReading
from app.nodes.alerts import DRONE_ACTIONS, AlertManager
from app.nodes.fusion import fuse
from app.nodes.perception import perceive
from app.nodes.rules import frame_rules, gap_rule, is_night, ops_day_start, safety_rules
from app.nodes.tracker import Tracker
from app.nodes.triage import enrich
from app.render import describe, render_log, zone_name
from app.sources import read_scenario


class LogLine(BaseModel):
    text: str  # "Blue Ford F150 spotted at garage, 12:00."
    source: Literal["llm", "fallback", "vision"]
    entity_id: str | None = None  # structured fields so the UI needn't parse text
    signature: str | None = None
    zone: str | None = None


Event = tuple[str, LogLine | Alert]  # kind: log | alert | alert_update | resolved | enriched


class Pipeline:
    def __init__(self, cfg: Config, conn: sqlite3.Connection | None = None, llm: LLM | None = None):
        self.cfg, self.conn, self.llm, self.clock = cfg, conn, llm, SimClock()
        self.tracker = Tracker(cfg.tracking.absent_close_min)
        self.alerts = AlertManager(cfg.alerts.re_notify_min)
        self.latest: TelemetryReading | None = None

    def process(self, event: Frame | TelemetryReading) -> list[Event]:
        """Everything is persisted before the events are returned (emitted)."""
        self.clock.advance(event.ts)
        now = self.clock.now()
        self.severity_before = {a.id: a.severity for a in self.alerts.alerts}  # tells re-notify from escalation
        out: list[Event]
        if isinstance(event, TelemetryReading):
            self.latest = event
            self.tracker.patrolled(event)
            if self.conn:
                db.write_telemetry(self.conn, event)
            out = [ev for rule_id, c in safety_rules(event, self.cfg).items()
                   for ev in self.alerts.condition(rule_id, c, now)]
        else:
            out = self._frame(event)
        out += self.alerts.condition("telemetry_gap", gap_rule(now, self.latest, self.cfg), now)
        if self.conn:
            db.write_state(self.conn, self.tracker, self.alerts.alerts)
            self.conn.commit()
        return out

    def _frame(self, frame: Frame) -> list[Event]:
        fused = fuse(frame, self.latest, self.cfg.tracking.max_telemetry_age_s)
        detections = perceive(fused, self.cfg.zones, self.llm)
        entities = self.tracker.update(fused, detections)
        self.last = (detections, entities)  # read by POST /inject
        if self.conn:
            db.write_frame(self.conn, fused, detections, entities)
        logs: list[Event] = [("log", LogLine(text=render_log(e, frame.ts, self.cfg.property.timezone),
                                             source=d.source, entity_id=e.entity_id, signature=e.signature,
                                             zone=e.zone)) for d, e in zip(detections, entities, strict=True)]
        candidates = [c for d, e in zip(detections, entities, strict=True)
                      for c in frame_rules(frame.frame_id, frame.ts, d, e, self.tracker.visits.values(), self.cfg)]
        return logs + [ev for c in candidates for ev in self.alerts.handle(c, self.clock.now())]

    def context(self, a: Alert) -> dict:
        """Why the rule fired, from state at this moment (UI explanation only; never read by rules or alerts)."""
        now, r, t = self.clock.now(), self.cfg.rules, self.latest
        e = self.tracker.entities.get(a.entity_id or "")
        drone = a.entity_id is None
        seen = None if drone or not a.zone else self.tracker.last_patrol_before(a.zone, now)
        night = "night hours" if is_night(now, self.cfg) else "day hours"
        detail = {
            "person_loitering": lambda: f"dwell {int(e.dwell_s // 60)} min >= {r.person_loitering.dwell_min:g} min, {night}",
            "after_hours_presence": lambda: f"{zone_name(a.zone)} is restricted, {night}",
            "repeat_vehicle_entry": lambda: f"{sum(v.entity_id == a.entity_id and v.start_ts >= ops_day_start(now, self.cfg)
                                                  for v in self.tracker.visits.values())} visits this ops day "
                                            f">= {r.repeat_vehicle_entry.visits}",
            "unknown_vehicle_restricted": lambda: f"{describe(e.signature)} not on allow-list, {zone_name(a.zone)} is restricted",
            "low_battery": lambda: f"battery {t.battery:g}% < {r.low_battery.below:g}%, drone {t.state.value}",
            "altitude_out_of_band": lambda: f"altitude {t.altitude:g} m outside {r.altitude_out_of_band.min_m:g}-"
                                            f"{r.altitude_out_of_band.max_m:g} m, drone {t.state.value}",
            "telemetry_gap": lambda: f"no telemetry for {int((now - t.ts).total_seconds())} s > {r.telemetry_gap.gap_s:g} s",
        }[a.rule_id]()
        return {"rule_detail": detail,
                "zone_unobserved_min": round((now - seen).total_seconds() / 60) if seen else None,
                "drone_action": DRONE_ACTIONS[a.rule_id].format(zone=zone_name(a.zone))}

    def enrich(self, events: list[Event]) -> list[Event]:
        """Run after process() has persisted and emitted: Triage each new or re-notified alert (not escalations)
        inline, persist, emit `enriched`."""
        if self.llm is None:
            return []
        out: list[Event] = []
        live = {a.id: a for a in self.alerts.alerts}
        ids = [p.id for kind, p in events
               if kind == "alert" or (kind == "alert_update" and self.severity_before.get(p.id) == p.severity)]
        for a in (live[i] for i in ids):
            now = self.clock.now()
            seen = self.tracker.last_patrol_before(a.zone, now) if a.zone else None
            minutes = round((now - seen).total_seconds() / 60, 1) if seen else None
            enrich(a, self.tracker.entities.get(a.entity_id or ""), minutes, self.latest, self.llm)
            out.append(("enriched", a.model_copy(deep=True)))
        if out and self.conn:
            db.write_state(self.conn, self.tracker, self.alerts.alerts)
            self.conn.commit()
        return out


def run_scenario(path: str | Path, cfg: Config, conn: sqlite3.Connection,
                 llm: LLM | None = None) -> list[tuple[datetime, Event]]:
    """Index a whole scenario into conn; returns every emitted event (then its enrichment) with its event time."""
    events, rejected = read_scenario(path)
    db.write_rejected(conn, rejected)
    p = Pipeline(cfg, conn, llm)
    out = []
    for e in events:
        emitted = p.process(e)
        out += [(e.ts, ev) for ev in emitted + p.enrich(emitted)]
    return out
