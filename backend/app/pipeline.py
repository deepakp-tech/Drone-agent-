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
from app.nodes.alerts import AlertManager
from app.nodes.fusion import fuse
from app.nodes.perception import perceive
from app.nodes.rules import frame_rules, gap_rule, safety_rules
from app.nodes.tracker import Tracker
from app.nodes.triage import enrich
from app.render import render_log
from app.sources import read_scenario


class LogLine(BaseModel):
    text: str  # "Blue Ford F150 spotted at garage, 12:00."
    source: Literal["llm", "fallback"]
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
