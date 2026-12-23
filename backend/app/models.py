from datetime import UTC
from enum import Enum
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, Field

# Timezone-aware on input (naive is rejected), normalised to UTC.
UtcDatetime = Annotated[AwareDatetime, AfterValidator(lambda d: d.astimezone(UTC))]


class ObjType(str, Enum):
    person = "person"
    vehicle = "vehicle"
    package = "package"
    animal = "animal"
    other = "other"


class Subtype(str, Enum):
    truck = "truck"
    van = "van"
    car = "car"
    motorcycle = "motorcycle"


class Action(str, Enum):
    enter = "enter"
    exit = "exit"
    stand = "stand"
    walk = "walk"
    park = "park"
    idle = "idle"
    unknown = "unknown"


class Severity(str, Enum):
    low = "LOW"
    medium = "MEDIUM"
    high = "HIGH"


# Compare severities with RANK[a] > RANK[b], never as strings.
RANK = {Severity.low: 1, Severity.medium: 2, Severity.high: 3}


class FlightState(str, Enum):
    docked = "docked"
    patrolling = "patrolling"
    returning = "returning"
    charging = "charging"


AIRBORNE = {FlightState.patrolling, FlightState.returning}


class VisionObject(BaseModel):
    """One box from an offline vision model plus its IoU-tracker id (clip feed, scripts/detect_clip.py)."""
    label: Literal["person", "car", "truck", "van", "forklift", "other"]
    color: str | None = None
    box: list[int] = Field(min_length=4, max_length=4)  # [ymin, xmin, ymax, xmax], 0-1000
    confidence: float = Field(ge=0, le=1)
    track_id: str | None = None
    zone: str | None = None  # from the box centre vs the zone outline (detect_clip.py); else the drone zone


class Frame(BaseModel):
    frame_id: str
    ts: UtcDatetime
    description: str = Field(min_length=1, max_length=500)
    track_ids: list[str] = []  # e.g. ["person_1"]; prefix = object type
    objects: list[VisionObject] = []  # boxes, when the frame came from a detector; then perception uses these


class TelemetryReading(BaseModel):
    ts: UtcDatetime
    zone: str
    altitude: float = Field(ge=0)
    battery: float = Field(ge=0, le=100)
    state: FlightState
    lat: float | None = None
    lon: float | None = None


class Detection(BaseModel):
    type: ObjType
    subtype: Subtype | None = None  # vehicles only
    color: str | None = None
    make: str | None = None
    model: str | None = None
    action: Action = Action.unknown
    zone: str | None = None  # from text; else filled from telemetry (FR-9)
    confidence: float = Field(ge=0, le=1)
    track_id: str | None = None
    source: Literal["llm", "fallback", "vision"]
    llm_model: str | None = None  # which LLM answered (source == "llm"); not the vehicle `model`


class EntityState(BaseModel):
    entity_id: str
    type: ObjType
    signature: str  # "vehicle:truck:blue:ford:f150"
    visits: int
    visit_open: bool
    visit_started: UtcDatetime
    first_seen: UtcDatetime
    last_seen: UtcDatetime
    last_confirmed_ts: UtcDatetime
    zone: str | None
    zone_since: UtcDatetime  # dwell = now - max(visit_started, zone_since)
    dwell_s: float  # lower bound: within current visit, current zone


class Alert(BaseModel):
    id: str
    rule_id: str
    severity: Severity
    entity_id: str | None  # None for telemetry rules
    zone: str | None  # telemetry rules: drone zone at first trigger, display only
    visit_no: int | None  # None for telemetry rules
    message: str
    suggested_action: str | None
    explanation: str | None = None  # Triage (LLM) only
    frame_ids: list[str]  # capped at 50
    first_ts: UtcDatetime
    last_ts: UtcDatetime
    last_notified_ts: UtcDatetime
    occurrences: int = 1
    unverified: bool = False
    source: Literal["template"] = "template"  # describes `message`, which rules write and nothing changes
    enrichment_source: Literal["llm", "fallback"] | None = None  # Triage provenance; None = not triaged
    enrichment_model: str | None = None  # which LLM wrote the enrichment
    action_guarded: bool = False  # the LLM's suggested action was replaced by the action guard
    status: Literal["new", "acknowledged", "resolved"] = "new"


class Answer(BaseModel):
    text: str
    cited_frame_ids: list[str]
    source: Literal["llm", "rules"]  # rules = the intent router
    llm_model: str | None = None


class Summary(BaseModel):
    text: str
    source: Literal["llm", "fallback"]
    llm_model: str | None = None
