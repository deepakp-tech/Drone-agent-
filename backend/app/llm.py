"""One LLM provider behind a file cache, a per-run call budget, a timeout and one retry (ARCH §6.3, T07).

Every AI node calls `LLM.structured` and catches `LLMUnavailable` to run its deterministic fallback.
"""

import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Any

from langchain_groq import ChatGroq
from pydantic import BaseModel

from app.config import Perception

CACHE = Path(__file__).resolve().parent.parent / "data" / "llm_cache.json"
DEFAULT_MODEL = "openai/gpt-oss-120b"  # override with LLM_MODEL; strict json_schema needs gpt-oss
log = logging.getLogger(__name__)


class LLMUnavailable(Exception):
    """No model, budget spent, or the provider failed or returned bad output twice."""


class LLM:
    def __init__(self, model: Any, budget: int, cache_path: Path | None = None, write_cache: bool = False,
                 timeout_s: float = 3):
        self.model, self.budget, self.calls, self.timeout_s = model, budget, 0, timeout_s  # model: chat model or None
        self.cache_path, self.write_cache = cache_path, write_cache
        self.cache: dict[str, Any] = json.loads(cache_path.read_text()) \
            if cache_path and cache_path.exists() else {}

    def structured[M: BaseModel](self, node: str, version: str, system: str, data: str, schema: type[M],
                                 timeout_s: float | None = None) -> M:
        """Cached by sha256(node, prompt version, input). `data` is the only variable part of the prompt.
        timeout_s: per call; default is the alert-path timeout (perception, triage)."""
        key = hashlib.sha256(f"{node}\n{version}\n{data}".encode()).hexdigest()
        if key in self.cache:
            return schema.model_validate(self.cache[key])
        for _ in range(2):  # one retry
            if self.model is None or self.calls >= self.budget:
                raise LLMUnavailable("no model or call budget spent")
            self.calls += 1
            try:
                out = self.model.with_structured_output(  # strict: constrained decoding to the schema
                    schema, method="json_schema", strict=True, timeout=timeout_s or self.timeout_s,
                ).invoke([("system", system), ("human", data)])
            except Exception as e:  # noqa: BLE001 - LLM boundary: provider, timeout, validation errors all retry
                log.warning("llm call failed: %r", e)
                continue
            self.cache[key] = out.model_dump(mode="json")
            if self.write_cache and self.cache_path:
                self.cache_path.write_text(json.dumps(self.cache, indent=1, sort_keys=True) + "\n")
            return out
        raise LLMUnavailable("failed twice")


def make_llm(p: Perception, write_cache: bool = False) -> LLM:
    """Provider from env. With no key the committed cache still answers; a miss falls back."""
    model = None
    if os.environ.get("LLM_PROVIDER", "groq") == "groq" and os.environ.get("GROQ_API_KEY"):
        model = ChatGroq(model=os.environ.get("LLM_MODEL", DEFAULT_MODEL), temperature=0, reasoning_effort="low",
                         max_retries=6 if write_cache else 0)  # cache build waits out 429s; live never does
    # TODO gemini: elif provider == "gemini": model = ChatGoogleGenerativeAI(model=...)
    return LLM(model, p.llm_call_budget, CACHE, write_cache, p.timeout_s)
