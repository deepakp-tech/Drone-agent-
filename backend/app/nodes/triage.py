"""Triage enrichment (ARCH §6.7): explains an alert after it was persisted and emitted.

Input is structured fields only (never frame text). It may change explanation, suggested_action and
enrichment_source (never `source`, which describes the rule-written message);
whether the alert exists, its severity and its message stay with the rules. On failure the template stays.
"""

import json

from pydantic import BaseModel, Field

from app.llm import LLM, LLMUnavailable
from app.models import Alert, EntityState

VERSION = "triage-2"
SYSTEM = """You are a security analyst for a property patrolled by a drone. You get one alert as JSON.
Write a one-sentence explanation for the owner and one short suggested action.
Use only the given fields. minutes_unobserved_before_this_frame is how long the drone had not looked at the zone
before this frame. If it is over 10, say the zone was unwatched for that long and you may suggest re-patrolling it.
Do not dispute the alert or change its severity."""
ALERT_FIELDS = {"rule_id", "severity", "zone", "visit_no", "occurrences", "unverified", "message", "first_ts"}
ENTITY_FIELDS = {"entity_id", "type", "signature", "visits", "dwell_s", "last_confirmed_ts"}


class Triage(BaseModel):
    explanation: str = Field(max_length=300)
    suggested_action: str = Field(max_length=120)


def enrich(alert: Alert, entity: EntityState | None, minutes_unobserved_before_this_frame: float | None,
           llm: LLM) -> None:
    """Updates the alert in place; when the LLM is unavailable the template action stays (`fallback`)."""
    data = {"alert": alert.model_dump(mode="json", include=ALERT_FIELDS),
            "entity": entity.model_dump(mode="json", include=ENTITY_FIELDS) if entity else None,
            "minutes_unobserved_before_this_frame": minutes_unobserved_before_this_frame}
    try:
        t = llm.structured("triage", VERSION, SYSTEM, json.dumps(data, sort_keys=True), Triage)
    except LLMUnavailable:
        alert.enrichment_source = "fallback"
        return
    alert.explanation, alert.suggested_action, alert.enrichment_source = t.explanation, t.suggested_action, "llm"
