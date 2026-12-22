"""One LLM provider behind a file cache, a per-run call budget, a timeout and one retry (ARCH §6.3, T07).

Models are tried in order: a 429 marks a model exhausted (60 s, or until the next UTC day for a daily limit)
and the next one is tried. Every AI node calls `LLM.structured` and catches `LLMUnavailable` to run its
deterministic fallback.
"""

import hashlib
import json
import logging
import os
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from langchain_groq import ChatGroq
from pydantic import BaseModel

from app.config import Perception

CACHE = Path(__file__).resolve().parent.parent / "data" / "llm_cache.json"
DEFAULT_MODELS = "openai/gpt-oss-120b,openai/gpt-oss-20b,qwen/qwen3.8-27b"  # override with LLM_MODELS
DAILY = re.compile(r"per day|\b[RT]PD\b", re.IGNORECASE)  # Groq names the limit in its 429 message
log = logging.getLogger(__name__)


class LLMUnavailable(Exception):
    """No model, budget spent, or the provider failed or returned bad output twice."""


class LLM:
    def __init__(self, models: Any, budget: int, cache_path: Path | None = None, write_cache: bool = False,
                 timeout_s: float = 3, now: Callable[[], datetime] | None = None):
        """models: [(name, chat model), ...] in preference order; a bare chat model or None is accepted too.
        now: wall clock for rate-limit windows only (quota is real time, not scenario time). Without one,
        time stands still, so a 429 exhausts that model for the life of this LLM."""
        self.models: list[tuple[str, Any]] = models if isinstance(models, list) else \
            [("model", models)] if models is not None else []
        self.budget, self.calls, self.timeout_s = budget, 0, timeout_s
        self.now = now or (lambda: datetime.min.replace(tzinfo=UTC))
        self.exhausted: dict[str, datetime] = {}  # model name -> usable again at
        self.cache_path, self.write_cache = cache_path, write_cache
        self.cache: dict[str, Any] = json.loads(cache_path.read_text()) \
            if cache_path and cache_path.exists() else {}

    def structured[M: BaseModel](self, node: str, version: str, system: str, data: str, schema: type[M],
                                 timeout_s: float | None = None) -> tuple[M, str | None]:
        """Returns (output, name of the model that wrote it). Cached by sha256(node, prompt version, input),
        whichever model answered; `data` is the only variable part of the prompt.
        timeout_s: per call; default is the alert-path timeout (perception, triage)."""
        key = hashlib.sha256(f"{node}\n{version}\n{data}".encode()).hexdigest()
        if key in self.cache:
            return schema.model_validate(self.cache[key]), self.cache[key].get("_model")
        failures = 0
        while failures < 2:  # one retry; a 429 moves to the next model without using it up
            name, model = self._available()
            if self.calls >= self.budget:
                raise LLMUnavailable("call budget spent")
            self.calls += 1
            try:
                out = model.with_structured_output(  # strict: constrained decoding to the schema
                    schema, method="json_schema", strict=True, timeout=timeout_s or self.timeout_s,
                ).invoke([("system", system), ("human", data)])
            except Exception as e:  # noqa: BLE001 - LLM boundary: provider, timeout, validation errors all retry
                log.warning("llm call to %s failed: %r", name, e)
                if getattr(e, "status_code", None) == 429:  # minute limit: 60 s; daily: next 00:00 UTC
                    now = self.now()
                    self.exhausted[name] = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0,
                        microsecond=0) if DAILY.search(str(e)) else now + timedelta(seconds=60)
                else:
                    failures += 1
                continue
            self.cache[key] = {**out.model_dump(mode="json"), "_model": name}
            if self.write_cache and self.cache_path:
                self.cache_path.write_text(json.dumps(self.cache, indent=1, sort_keys=True) + "\n")
            return out, name
        raise LLMUnavailable("failed twice")

    def _available(self) -> tuple[str, Any]:
        """First model not rate-limited right now."""
        now = self.now()
        for name, model in self.models:
            if self.exhausted.get(name, now) <= now:
                return name, model
        raise LLMUnavailable("no model available")


def make_llm(p: Perception, write_cache: bool = False) -> LLM:
    """Provider from env. With no key the committed cache still answers; a miss falls back."""
    models = []
    if os.environ.get("LLM_PROVIDER", "groq") == "groq" and os.environ.get("GROQ_API_KEY"):
        names = [n.strip() for n in os.environ.get("LLM_MODELS", DEFAULT_MODELS).split(",") if n.strip()]
        models = [(n, ChatGroq(model=n, temperature=0, reasoning_effort="low",
                               max_retries=6 if write_cache else 0)) for n in names]  # cache build waits out 429s
    # TODO gemini: elif provider == "gemini": models = [(n, ChatGoogleGenerativeAI(model=n)) ...]
    return LLM(models, p.llm_call_budget, CACHE, write_cache, p.timeout_s, now=lambda: datetime.now(UTC))
