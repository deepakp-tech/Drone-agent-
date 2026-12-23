from datetime import time
from pathlib import Path
from zoneinfo import available_timezones

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import Severity


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # unknown keys fail


class NightHours(Strict):
    start: time
    end: time


class Property(Strict):
    timezone: str
    night_hours: NightHours
    ops_day_start: time
    dock: tuple[float, float]  # site-map position in metres; not a zone, so nothing is ever detected "at the dock"

    @field_validator("timezone")
    @classmethod
    def _known_tz(cls, v: str) -> str:
        if v not in available_timezones():
            raise ValueError(f"unknown timezone {v!r}")
        return v


class Zone(Strict):
    restricted: bool = False
    aliases: list[str] = []
    pos: tuple[float, float] | None = None  # site-map position in metres (x east, y north of the dock); display only


class Tracking(Strict):
    absent_close_min: float = Field(gt=0)
    max_telemetry_age_s: float = Field(gt=0)


class Perception(Strict):
    timeout_s: float = Field(gt=0)
    unverified_below: float = Field(ge=0, le=1)
    llm_call_budget: int = Field(ge=0)


class Alerts(Strict):
    re_notify_min: float = Field(gt=0)


class Rule(Strict):
    enabled: bool = True
    severity: Severity


class PersonLoitering(Strict):
    enabled: bool = True
    dwell_min: float = Field(gt=0)
    severity_day: Severity
    severity_night: Severity


class RepeatVehicleEntry(Rule):
    visits: int = Field(ge=2)


class UnknownVehicleRestricted(Rule):
    allow_list: list[str] = []


class LowBattery(Rule):
    below: float = Field(gt=0, le=100)


class AltitudeOutOfBand(Rule):
    min_m: float = Field(ge=0)
    max_m: float = Field(gt=0)


class TelemetryGap(Rule):
    gap_s: float = Field(gt=0)


class Rules(Strict):
    person_loitering: PersonLoitering
    after_hours_presence: Rule
    repeat_vehicle_entry: RepeatVehicleEntry
    unknown_vehicle_restricted: UnknownVehicleRestricted
    low_battery: LowBattery
    altitude_out_of_band: AltitudeOutOfBand
    telemetry_gap: TelemetryGap


class Config(Strict):
    property: Property
    zones: dict[str, Zone] = Field(min_length=1)
    tracking: Tracking
    perception: Perception
    alerts: Alerts
    rules: Rules


def load_config(path: str | Path) -> Config:
    """Invalid YAML or config raises, which stops the app at startup (FR-10)."""
    return Config.model_validate(yaml.safe_load(Path(path).read_text()))
