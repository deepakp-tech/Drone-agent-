"""Scenario file -> one time-ordered stream of Frame and TelemetryReading events (FR-1, FR-2)."""

import heapq
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError

from app.models import Frame, TelemetryReading

Event = Frame | TelemetryReading


class Rejected(BaseModel):
    kind: Literal["frame", "telemetry"]
    raw: str
    reason: str


def read_scenario(path: str | Path) -> tuple[list[Event], list[Rejected]]:
    data = json.loads(Path(path).read_text())
    rejected: list[Rejected] = []
    frames = _validated(data["frames"], Frame, "frame", rejected)
    telemetry = _validated(data["telemetry"], TelemetryReading, "telemetry", rejected)
    # Each stream is already in order; merge them. On equal ts, telemetry sorts before the frame.
    events = heapq.merge(telemetry, frames, key=lambda e: (e.ts, isinstance(e, Frame)))
    return list(events), rejected


def _validated(records: list[dict], model: type[Event], kind: str, rejected: list[Rejected]) -> list[Event]:
    out: list[Event] = []
    for raw in records:
        try:
            event = model.model_validate(raw)
        except ValidationError as e:
            reason = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
            rejected.append(Rejected(kind=kind, raw=json.dumps(raw), reason=reason))
            continue
        # TODO(live source): per-stream order is enough for a file. A live source (inject, real video)
        # must also reject an event older than the pipeline clock (ARCH §4), across both streams.
        if out and event.ts < out[-1].ts:
            rejected.append(Rejected(kind=kind, raw=json.dumps(raw), reason="out_of_order"))
            continue
        out.append(event)
    return out
