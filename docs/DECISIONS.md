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

## T03 — fusion + fallback perception
- `fuse(frame, latest, max_age_s)` is a pure function over the latest reading the pipeline holds; a reading newer than the frame is ignored, staleness is strict `>` and the stale zone is still passed on. Rejected: a stateful `Fusion` class or a bisect over all telemetry — the event stream is already ordered, so the caller's "latest" is the as-of row.
- Fallback perception emits one detection per object type (from nouns, models or track-id prefixes); colour goes to the vehicle, else the first object; make/subtype inferred from the model (`f150` → ford, truck). Rejected: per-noun detections with nearest-attribute binding — more code, no scenario line needs it. Limitation: two track ids of the same type in one frame share one detection.
- Zone = last zone name/alias in the text (destination), else the drone zone, applied inside the fallback. The T07 LLM path must apply the same `or drone_zone` step.
- Confidence = `min(0.95, 0.5 + 0.1·literal + 0.05·inferred)`, halved when hedged ("possibly", "hard to tell", …). Colour vocab includes dark, black, white, silver, grey/gray (normalised to grey).

## T02c — scenario fixes
- Added f020 (00:15, "main gate clear, no one present") so the visit-closing observed absence is visible in the frame log, not only implied by telemetry. Moved the low-confidence frame to 01:30 at the restricted warehouse back door so it produces an `unverified` HIGH alert instead of nothing.
- Frame ids are now assigned in time order (generator sorts before numbering). Rejected: keeping old ids and inserting out of order — ids that don't follow time would confuse citations and the frame explorer.
- `f150` → subtype truck was already in `MODELS`; added a test that all seven F150/truck/pickup frames parse as vehicle+truck rather than changing code.

## T04 — tracker + coverage model
- Observed absence starts at the first frame whose `drone_zone` is the entity's zone without detecting it, and closes the visit after `absent_close_min`; frames elsewhere never add to it. Added f020b (00:30, "main gate clear") so person_1's visit closes. Rejected: measuring absence from `last_confirmed_ts`. It needs no scenario change, but it counts time when the zone was unobserved.
- A closed visit's `end_ts` = `last_confirmed_ts` (what we know). `left_by` = start of the absence, so the exit happened in `(end_ts, left_by]`.
- Entities created from a track id are never matched by signature, so "possibly someone" at 01:30 is `auto_person_1`, not person_1. Auto-generated ids are `auto_{type}_{n}`, so they can never collide with a frame track id. There is no "recent" filter on wildcard merges.
- Tracker reads time from the frame's event timestamp (the same value the clock is advanced to) instead of holding a Clock. Rejected: injecting the clock, which adds a parameter and gives the same value.

## T05 — rules, alert manager, renderer
- Message templates live in `rules.py` (the candidate carries its message), fixed suggested actions in `alerts.py` (`ACTIONS`). Rejected: ARCH §6.6's `fallbacks.py`, which T05 does not name. The "Re-patrol main_gate" variant is dropped: the frame that creates a loitering alert has just observed the zone, so it could never fire at creation. Moved to T07 Triage.
- `unknown_vehicle_restricted` uses an exact signature match against the allow-list, so an unidentifiable vehicle (`vehicle:_:_:_:_`) is unknown. Rejected: wildcard compatibility, which would let any vague vehicle match the F150.
- `repeat_vehicle_entry` fires only on the frame that opens the visit (`visit_started == ts`). Rejected: firing on every frame of the visit, which, with zone in the key, opened a second row at 17:40 (main_gate → garage) and re-notified at 18:30.
- `Pipeline` emits `(kind, Alert)` copies and runs the gap check after each event, so a telemetry reading resolves the gap before it can fire. Log lines (`render_log`) exist but the pipeline does not return detections yet; T06 wires them into the CLI and indexer.

## T06 — DB, indexer, query tools, CLI
- `Pipeline.process()` returns one ordered stream of `(kind, payload)`: `log` (a `LogLine` with text + source) and `alert | alert_update | resolved`, the SSE kinds T08 needs. It writes everything to SQLite and commits before returning (T16). Rejected: returning `(logs, alerts)` separately, which T08 would have to re-merge.
- After each event, `write_state` upserts every entity, visit and alert. That covers visits closed by absence and repeats that were collapsed without an emit. Rejected: dirty-row tracking, more code for a tiny table. The `entities` table mirrors `EntityState`, and `visits` adds `left_by`.
- Query tools never select `description`. `get_events(text=)` uses FTS5 only to pick frame ids, with the input quoted as one phrase. `as_of` cuts by event time, but entity and alert rows hold end-of-run state (e.g. final severity).
- The fallback router lives in `agent.py`, where T09's LLM loop will wrap it. Rejected: putting it in `cli.py` (over the 80-line cap) or in `fallbacks.py`. `ask` re-indexes the scenario into `:memory:` on each call. Rejected: a shared `drone.db` file, which can go stale.

## T07 — LLM layer, Perception, Triage, Summary
- LLM perception decides only which objects and fields the text describes. Zone, track ids, vocab and confidence come from `finalise()` in `fallbacks.py`, which both paths share. The model's own confidence is ignored: it is uncalibrated and varies run to run, so `unverified` (and the alerts it marks) would mean different things in LLM and fallback modes. Free-text fields must be one `[a-z0-9]` token and `color` must be in the vocab, so injected text can't ride into the signature and from there into later prompts. Rejected: trusting LLM fields as-is.
- Triage writes a new `explanation` field and may replace `suggested_action`. `message` is never touched, so rendered alert lines are identical with the LLM on or off. It runs in `Pipeline.enrich()` after `process()` has persisted and returned the alert, and emits a separate `enriched` event. Rejected: triaging before the alert is emitted, which would delay it by up to the 3 s timeout.
- `llm.py` owns retry (1), budget (counts every attempt) and the cache (`sha256(node, prompt version, input)`). With no key the committed cache still answers and a miss falls back, so `--llm` stays deterministic. Groq only; Gemini is a TODO line. Rejected: LangChain's own `max_retries`, which retries network errors only, not a reply with no tool call (`with_structured_output` returns `None`).
- Summary input is `summary_stats` plus alert `(rule_id, severity, zone, status)`, never frame text. The template moved into `_summary_template` so the `ask` summary intent and the fallback share it.
- Triage also runs on re-notify updates (not escalations), with `minutes_unobserved_before_this_frame`. This is taken from the coverage snapshot made before the frame updates it, so at 00:01 it reads 51 min: the last frame with the drone at main_gate was 23:10. Coverage counts frames, not telemetry. Re-notify and escalation both emit `alert_update`, so the pipeline tells them apart by comparing severity before and after the event. Rejected: a new event kind from the alert manager, which would change the SSE contract.
- `Alert.source` is always `template`: it describes `message`, which only rules write. Triage provenance goes in `enrichment_source` (`llm` | `fallback` | None). The CLI tags alert lines `[rule]` and enriched lines with `enrichment_source`. Rejected: setting `source="llm"` on enrichment, which made an alert line look LLM-made.
- Cache build hit Groq's free tier at 10 requests/minute (12 × 429 errors), not timeouts or schema errors. With `--write-cache` the Groq client retries up to 6 times, honouring `retry-after`. The live path keeps `max_retries=0`, so an alert never waits on a retry. Rejected: raising the perception timeout to 5 s, which would not have fixed a 429.
- Triage coverage now comes from telemetry. `tracker.patrolled()` records each airborne reading per zone, and `minutes_since_zone_observed` = now − the last patrol reading *strictly before* the alert time. Telemetry at the frame's own timestamp is processed first and would otherwise always give 0. Results: 00:01 → 47 min (last main-gate reading 23:14), 17:30 → 11 min (routine gap). The prompt only calls a zone unwatched above 15 min. Visits and absence stay frame-based. Rejected: frame-based coverage, which said "310 min unwatched" because the scenario has only 22 frames. Also rejected: `now − last patrol`, which reads 0 at 00:01.
- Safety alerts are triaged with no zone and no coverage, plus a note that the alert concerns the drone. Rejected: passing the display zone, which the model treated as where the problem was.
- Removed `maxLength` from the LLM schemas. Groq strict mode doesn't stop the model breaking it; it rejects the reply after generation with a 400. Length is asked for in the prompt instead.
- T07 polish: triage gets `unverified` + `drone_observing_zone` (latest telemetry airborne in the alert zone) for zone alerts, and `drone: {state, battery}` for drone alerts; advice rules live in the prompt (triage-5). Rejected: deterministic action rewriting, since rules already own the template action and triage only explains.
- T07 polish: summary post-check pairs each LOW/MEDIUM/HIGH ("low battery" excepted) with the nearest rule keyword within 40 chars; a mismatch with the alert list returns the template summary (`fallback`). Rejected: asking the model for structured per-rule severities, since that adds a schema to check a sentence that should just be accurate. A false mismatch (e.g. "high altitude") only costs the LLM sentence.
- Cache: Groq free tier is also capped at 100 requests/day for gpt-oss-120b; the rebuild was incremental, then pruned to keys a cache-only run reads (26).
