"""One event at a time: telemetry -> safety rules; frame -> fuse, perceive, track, security rules (ARCH §4)."""

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from app import db
from app.clock import SimClock
from app.config import Config
from app.fallbacks import perceive_fallback
from app.models import Alert, Frame, TelemetryReading
from app.nodes.alerts import AlertManager
from app.nodes.fusion import fuse
from app.nodes.rules import frame_rules, gap_rule, safety_rules
from app.nodes.tracker import Tracker
from app.render import render_log
from app.sources import read_scenario


class LogLine(BaseModel):
    text: str  # "Blue Ford F150 spotted at garage, 12:00."
    source: Literal["llm", "fallback"]


Event = tuple[str, LogLine | Alert]  # kind: log | alert | alert_update | resolved


class Pipeline:
    def __init__(self, cfg: Config, conn: sqlite3.Connection | None = None):
        self.cfg, self.conn, self.clock = cfg, conn, SimClock()
        self.tracker = Tracker(cfg.tracking.absent_close_min)
        self.alerts = AlertManager(cfg.alerts.re_notify_min)
        self.latest: TelemetryReading | None = None

    def process(self, event: Frame | TelemetryReading) -> list[Event]:
        """Everything is persisted before the events are returned (emitted)."""
        self.clock.advance(event.ts)
        now = self.clock.now()
        out: list[Event]
        if isinstance(event, TelemetryReading):
            self.latest = event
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
        detections = perceive_fallback(fused, self.cfg.zones)
        entities = self.tracker.update(fused, detections)
        if self.conn:
            db.write_frame(self.conn, fused, detections, entities)
        logs: list[Event] = [("log", LogLine(text=render_log(e, frame.ts, self.cfg.property.timezone),
                                             source=d.source)) for d, e in zip(detections, entities, strict=True)]
        candidates = [c for d, e in zip(detections, entities, strict=True)
                      for c in frame_rules(frame.frame_id, frame.ts, d, e, self.tracker.visits.values(), self.cfg)]
        return logs + [ev for c in candidates for ev in self.alerts.handle(c, self.clock.now())]


def run_scenario(path: str | Path, cfg: Config, conn: sqlite3.Connection) -> list[tuple[datetime, Event]]:
    """Index a whole scenario into conn; returns every emitted event with its event time."""
    events, rejected = read_scenario(path)
    db.write_rejected(conn, rejected)
    p = Pipeline(cfg, conn)
    return [(e.ts, ev) for e in events for ev in p.process(e)]
