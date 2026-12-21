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

## T02 — scenario + event source
- `read_scenario` returns `(events, rejected)` lists and yields the existing `Frame`/`TelemetryReading` models directly. Rejected: separate `FrameEvent`/`TelemetryEvent` wrappers and a `TextFrameSource` class — no extra state or fields to justify them.
- Out-of-order is checked per stream (frames, telemetry) in file order, then the two sorted streams are merged with `heapq.merge`, key `(ts, is_frame)` so telemetry wins ties. Rejected: sort everything — it would silently "fix" out-of-order input instead of rejecting it as FR-2/ARCH §4 require.
- Scenario telemetry every 5 min (= `gap_s`, which must be exceeded to fire) plus one reading at every frame time; patrol zones are scheduled so the coverage model sees the PRD §10 story (details in `docs/ai_usage.md`).

## T02b — telemetry cadence fix
- Telemetry every 60 s while patrolling/returning and every 300 s while docked/charging; `max_telemetry_age_s` stays 120; `telemetry_gap` fires only on gap > `gap_s` (strict). Rejected: the T02 5-min cadence — readings exactly `gap_s` apart made correctness depend on `>` vs `>=` and on placing a reading at every frame time.
- Late frames: kept per-stream out-of-order rejection for the file source, with a TODO in `sources.py`. A live source (inject, real video) must also reject events older than the pipeline clock across both streams (ARCH §4).

