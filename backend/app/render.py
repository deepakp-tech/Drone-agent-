"""Log and alert lines, rendered in the property timezone (PRD §7)."""

from datetime import datetime
from zoneinfo import ZoneInfo

from app.models import Alert, EntityState


def describe(sig: str) -> str:
    """'vehicle:truck:blue:ford:f150' -> 'Blue Ford F150'; 'vehicle:van:dark:_:_' -> 'Dark van'."""
    typ, sub, color, make, model = (None if p == "_" else p for p in sig.split(":"))
    text = " ".join(w for w in (color, make and make.title(), model.upper() if model else sub or typ) if w)
    return text[0].upper() + text[1:]


def zone_name(zone: str | None) -> str:
    return (zone or "unknown zone").replace("_", " ")


def hhmm(ts: datetime, tz: str) -> str:
    return ts.astimezone(ZoneInfo(tz)).strftime("%H:%M")


def render_log(e: EntityState, ts: datetime, tz: str) -> str:
    """Uses the merged entity, so a partial frame ("blue truck") still reads "Blue Ford F150"."""
    return f"{describe(e.signature)} spotted at {zone_name(e.zone)}, {hhmm(ts, tz)}."


def render_alert(a: Alert, ts: datetime, tz: str) -> str:
    line = f"[{a.severity.value}] {a.message}, {hhmm(ts, tz)}."
    return f"{line} (unverified)" if a.unverified else line
