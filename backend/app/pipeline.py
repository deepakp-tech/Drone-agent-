"""One event at a time: telemetry -> safety rules; frame -> fuse, perceive, track, security rules (ARCH §4)."""

from app.clock import SimClock
from app.config import Config
from app.fallbacks import perceive_fallback
from app.models import Frame, TelemetryReading
from app.nodes.alerts import AlertManager, Event
from app.nodes.fusion import fuse
from app.nodes.rules import frame_rules, gap_rule, safety_rules
from app.nodes.tracker import Tracker


class Pipeline:
    def __init__(self, cfg: Config):
        self.cfg, self.clock = cfg, SimClock()
        self.tracker = Tracker(cfg.tracking.absent_close_min)
        self.alerts = AlertManager(cfg.alerts.re_notify_min)
        self.latest: TelemetryReading | None = None

    def process(self, event: Frame | TelemetryReading) -> list[Event]:
        self.clock.advance(event.ts)
        now = self.clock.now()
        if isinstance(event, TelemetryReading):
            self.latest = event
            out = [ev for rule_id, c in safety_rules(event, self.cfg).items()
                   for ev in self.alerts.condition(rule_id, c, now)]
        else:
            out = self._frame(event)
        return out + self.alerts.condition("telemetry_gap", gap_rule(now, self.latest, self.cfg), now)

    def _frame(self, frame: Frame) -> list[Event]:
        fused = fuse(frame, self.latest, self.cfg.tracking.max_telemetry_age_s)
        detections = perceive_fallback(fused, self.cfg.zones)
        entities = self.tracker.update(fused, detections)
        candidates = [c for d, e in zip(detections, entities, strict=True)
                      for c in frame_rules(frame.frame_id, frame.ts, d, e, self.tracker.visits.values(), self.cfg)]
        return [ev for c in candidates for ev in self.alerts.handle(c, self.clock.now())]
