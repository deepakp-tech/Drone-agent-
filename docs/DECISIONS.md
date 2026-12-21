## T00b — skeleton
- Deps stay in `backend/requirements.txt` (already pinned); `backend/pyproject.toml` holds only pytest config. Rejected: moving deps into pyproject — two sources of truth.
- `index.html` lives in `backend/static/` and is served by `FileResponse` at `/`. Rejected: `StaticFiles` mount — not needed for one file until the frontend build lands (T08/T11).
- Dockerfile copies only `backend/`, so no `.dockerignore` is needed. Shell-form `CMD` so `$PORT` expands; one uvicorn worker.
- Makefile uses `.venv/bin/python` when present, else `python3`. `make demo` is wired but fails until the CLI exists (T06).

## T01 — models, clock, config
- `Severity` stays a str Enum ("HIGH" in JSON/UI) with a separate `RANK` dict for comparisons. Rejected: `IntEnum` — API and UI would show 3 instead of "HIGH".
- One `UtcDatetime` annotated type (pydantic `AwareDatetime` + convert to UTC) on every model datetime: naive input is rejected, aware input is normalised. Rejected: per-model validators — repeated code.
- `SimClock` only, no `Clock` Protocol: there is one implementation and tests use it directly. Ties (`ts == now`) are allowed because telemetry and a frame can share a timestamp.
- Config: one Pydantic model per section and per rule, all `extra="forbid"`, so a typo in `rules.yaml` fails at startup. Timezone is checked against `available_timezones()` (raises `ValueError`, which pydantic reports) because `ZoneInfo()` raises a `KeyError` subclass that pydantic does not convert.

