"""As-of join of a frame with the latest telemetry at or before it (FR-4, ARCH §6.2)."""

from pydantic import BaseModel

from app.models import Frame, TelemetryReading


class FusedFrame(BaseModel):
    frame: Frame
    drone_zone: str | None
    altitude: float | None
    battery: float | None
    telemetry_stale: bool


def fuse(frame: Frame, latest: TelemetryReading | None, max_age_s: float) -> FusedFrame:
    if latest is None or latest.ts > frame.ts:  # never use a reading from the future
        return FusedFrame(frame=frame, drone_zone=None, altitude=None, battery=None, telemetry_stale=True)
    stale = (frame.ts - latest.ts).total_seconds() > max_age_s
    return FusedFrame(frame=frame, drone_zone=latest.zone, altitude=latest.altitude, battery=latest.battery,
                      telemetry_stale=stale)
