# TICKETS — Drone Security Analyst Agent (2-day build)

Budget: ~22h build + report + video. No slack. Cut-lines at the bottom are pre-decided; do not renegotiate them at 2 a.m.

Day 1 (Dec 22): T00–T07 → P0 complete, LLM nodes in, CLI demo works.
Day 2 (Dec 23): T08–T12 + report + video → deployed, submitted.

Every ticket: plan mode → review plan → tests first → implement → `make test` green → append to `docs/DECISIONS.md` → commit `T0X: <summary>`.

---

## T00 — Setup, doc patch, deploy skeleton (45 min)
- Repo layout per ARCHITECTURE §14. `Makefile`: `demo test api web deploy`.
- Patch `docs/ARCHITECTURE.md` + `docs/PRD.md` with the "Design fixes" list (below) BEFORE any code.
- FastAPI `GET /health` + static `index.html` served by FastAPI. Dockerfile (single uvicorn worker). Deploy to host. **Get the public URL now.**
- Check host sleep/cold-start behaviour from an incognito window.
- Done when: public URL returns `{"ok": true}`.

## T01 — Models, clock, config (45 min)
- `models.py`: as ARCH §5 plus: `Severity` with explicit rank (`IntEnum` or `RANK` dict, never string compare); `Detection.subtype` (truck|van|car|motorcycle|None); `TelemetryReading.state` (docked|patrolling|returning|charging); all datetimes UTC-aware.
- `clock.py`: `SimClock.advance` monotonic, raises backwards.
- `config.py` + `rules.yaml`: add `ops_day_start: "05:00"`, `tracking.absent_close_min`, `alerts.re_notify_min`, `perception.unverified_below`. Unknown keys fail.
- Tests: severity ordering, bad yaml fails, clock backwards raises.

## T02 — Scenario + event source (1h)
- Use an LLM to draft `data/scenario.json` from PRD §10, then hand-verify every beat. Log the prompt in `docs/ai_usage.md` (counts as "AI-generated component").
- Telemetry: drone `docked` until 11:50, `patrolling` with zone sequence that matches frames; main_gate NOT observed between 23:20 and 00:01 (drone at dock/link loss) — this exercises the coverage model.
- Include: malformed frame (23:15), injection frame (23:20), one low-confidence frame ("possibly someone near garage, hard to tell"), F150 frames with partial attributes ("F150 exits", "blue truck at garage").
- `sources.py`: merged stream, telemetry before frame on tie, invalid → `rejected` with reason, out-of-order → rejected.
- Tests: T13 malformed, ordering tie-break.

## T03 — Fusion + fallback perception (1h15)
- `fusion.py`: as-of join, `telemetry_stale`.
- `fallbacks.py`: vocab normaliser (F-150/F150/f 150 → f150; truck/pickup → vehicle+truck; van → vehicle+van). Zone = last-mentioned zone in text (destination), else drone zone. Evidence-based confidence: fields literally matched vs inferred.
- Tests: T9 as-of, perception on 10 scenario lines → expected Detection objects.

## T04 — Tracker + coverage model (2h) ← key "reasoning" feature
- Wildcard signature merge: missing fields match anything; exactly one compatible entity → merge + fill fields; >1 → new entity, log `ambiguous`.
- Visit state open/closed. `exit` closes. New visit only if closed or observed-absent ≥ `absent_close_min`. `enter` on an open visit does NOT start a new one.
- Coverage: per zone `last_observed_ts` from telemetry (state=patrolling). A zone observed with entity not detected = observed absence. Unobserved time never closes a visit. Dwell reported as lower bound + `last_confirmed_ts`.
- `visits` table data: (entity_id, visit_no, start, end, zones).
- Tests: T1 truck logged, T2 visits==2 with partial-attribute frames, T10 dwell survives gap, NEW T22 person stays same visit across 23:20→00:01 unobserved gap.

## T05 — Rules, alert manager, renderer (2h)
- Rules per ARCH §6.5 + `flight_state` gating: `low_battery` and `altitude_out_of_band` only when airborne. `is_night` wrap-aware. `repeat_vehicle_entry` counts visits within ops day.
- Alert key = `(rule_id, entity_id, zone, visit_no)`. Repeat → update `last_ts`, `occurrences`, cap `frame_ids` at 50. Escalation by rank → `alert_update`. `re_notify_min` elapsed → `alert_update` with new rendered line. Telemetry gap gets `resolved` when telemetry returns.
- Deterministic `suggested_action` per rule (e.g. low_battery airborne → "Return drone to dock"; loitering + zone unobserved > 10 min → "Re-patrol main_gate").
- `render.py`: log `"<Desc> spotted at <zone>, HH:MM."`, alert `"[SEV] <msg>, HH:MM."` using the event's local time.
- Tests: T3 midnight (MEDIUM→HIGH at 23:00, one row, `Person loitering at main gate, 00:01.` emitted on re-notify), T4 daytime no HIGH, T5 night wrap, T6 dedup, T7 escalation, T8 safety, NEW T23 docked drone → no altitude/battery alerts, T11 unverified.

## T06 — DB, indexer, query tools, CLI (1h30) → P0 CHECKPOINT
- SQLite UTC ISO text; tables per ARCH §8 + `visits`; index on telemetry ts.
- `query.py` tools take `as_of`; return structured rows (NO raw description to any LLM).
- Typer CLI: `run`, `ask` (fallback router only for now: objects_seen, events_for_object, visit_count, alerts, summary; synonym map truck→vehicle/truck).
- Tests: T12 index queries, "show all truck events" → only subtype=truck, T20 determinism, T16 persist-before-emit.
- Done when: `make demo` prints every PRD §7 sample line. Commit + tag `p0`.

## T07 — LLM layer + Perception/Triage/Summary (1h30)
- `llm.py`: one provider via env (Groq or Gemini), `with_structured_output`, timeout 3s, 1 retry, budget, **file cache committed to repo** (`data/llm_cache.json`) so demo/boot is deterministic and free.
- Perception LLM path (delimited data block, no tools). Triage inline, edits only message/suggested_action/source. Summary from structured log.
- Triage input includes minutes_since_zone_observed; the LLM may recommend a re-patrol.
- Tests (StubLLM): T14 fallback on failure, T15 injection: alerts identical, and prompts AFTER perception never contain raw text. T17 enrich only allowed fields.

---

## T08 — API + replay + inject + guards (1h30) — Day 2 morning
- At startup: process scenario twice (llm-cached run, fallback run) into two DBs. Replay = per-SSE-client stream of stored events with `speed` param. No global start/reset, no 409.
- Endpoints: `/stream?speed&mode`, `/frames`, `/alerts`, `/entities/{id}`, `/ask`, `/summary`, `/diff` (llm vs fallback alerts), `/eval`, `POST /inject` (runs on a deep copy of end-of-day state, returns detections + alerts, persists nothing).
- Per-IP rate limit on `/ask` and `/inject`; daily LLM budget → auto fallback, surfaced as `source: fallback`.
- Serve built frontend from `/`. Deploy. T21 smoke.

## T09 — Q&A agent (1h30)
- Plain tool-calling loop, max 3 steps (LangGraph optional, not required).
- Post-checks: cited ids ⊆ tool-result ids; numbers in answer ⊆ numbers in tool results; else fallback router.
- Tests: T18, T19, "Did a helicopter land?" → can't-answer.

## T10 — Eval harness (2h) ← run in parallel with T11 (separate worktree)
- `data/scenario_noisy.json`: LLM-generated ~40 frames, synonyms/typos/vague phrasing; hand-label ground truth (`data/labels_noisy.json`).
- `make eval` → `eval_results.json` + markdown table: per-field perception accuracy (LLM vs regex), alert precision/recall, Q&A accuracy on 15 questions, p50 latency, LLM calls/frame.
- Numbers go straight into the report. Bad numbers are fine; explain them.

## T11 — Frontend (3h) ← parallel worktree, `frontend/` only
- React+Vite+Tailwind, hand-written TS types from T08 contract. Built into backend static dir.
- Views: (1) Live feed + alerts (replay speed, severity cards, in-place updates, source/unverified badges, click → frames + rule), (2) Frame explorer (filters, table, activity-by-hour with alert markers), (3) Chat + summary, (4) **Proof tab**: LLM on/off alert diff, inject-a-frame panel, eval table.
- Empty/loading/error states. Must look clean at 1366px.

## T12 — Final deploy + smoke (30 min)
- Incognito, phone, second tab simultaneously. Cold start time noted. Kill LLM key → app still works.

## R1 — Report (3h)  R2 — Video (1h30)
See "Report outline" and "Video script" below.

---

## Design fixes to patch into ARCHITECTURE.md (T00)
1. Severity compared by rank, not string.
2. Wildcard signature merge + vocab normalisation; `subtype` field.
3. `TelemetryReading.state`; safety rules gated on airborne.
4. Alerts keyed by visit; `re_notify_min`; `resolved` for gap alerts.
5. Injection claim → "raw frame text never reaches a prompt after Perception"; query tools return structured fields only.
6. UTC storage, ops day boundary.
7. Visit open/closed; `enter` on open visit is not a new visit; `exit` closes.
8. `visits` table.
9. Coverage model (observed vs unobserved zones).
10. Startup precompute + per-client replay replaces global replay/reset/409. Inject runs on a state copy.
11. Async triage queue removed (inline, timeout). Async noted under scaling.

## Cut-lines (pre-decided)
- Behind at Day 1 22:00 → T07 ships Perception + Summary only; Triage stays template.
- Behind at Day 2 13:00 → T10 drops Q&A eval, keeps perception + alert eval.
- Behind at Day 2 16:00 → T11 drops Frame explorer chart and inject panel (keep LLM diff).
- Report and video time is NOT cuttable. Start R1 by 18:00 Day 2 regardless.
- Stretch (only if done by 15:00 Day 2): precomputed VLM captions for a short real clip via `VideoFileSource`.

## Report outline (Google Doc, ~5–6 pages)
1. Problem + owner value (half page) and 3 key requirements.
2. Architecture diagram + the 5 design principles, each with the failure it prevents.
3. Key decisions + what you tried and rejected (from DECISIONS.md): LLM-decides vs rules-decide, cooldown vs visit-keyed alerts, signature vs wildcard merge, continuous vs coverage-aware tracking.
4. Eval results table + honest failure analysis.
5. Guardrails: injection, LLM-down, low confidence.
6. Scaling with numbers: frames/drone/day, tiered perception (gate → detector → VLM), cost/drone-hour estimate, per-drone partitioned stream, watermark reorder buffer, retention.
7. How AI was used (Claude Code ticket workflow, scenario generation, rule drafting, eval data) — with what you corrected.
8. Limitations + next steps.

## Video script (6–7 min)
0:00 problem + what owner gets · 0:45 architecture in 60s · 1:45 live replay: F150 log, 2 visits, loitering MEDIUM→HIGH at 23:00, 00:01 re-notify with dwell lower bound · 3:15 LLM off → identical alerts (diff tab) · 3:45 injection frame → no effect · 4:15 inject your own frame live · 4:45 chat: objects, truck visits, helicopter → can't-answer, citations clickable · 5:30 eval numbers + one failure you found · 6:15 how you worked: tickets, git log, DECISIONS.md · 6:45 scaling in 30s.
