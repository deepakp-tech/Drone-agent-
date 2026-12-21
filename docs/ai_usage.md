# AI usage log

## T02 — `backend/data/scenario.json` (AI-generated component)

Drafted by Claude (Opus 5.5, Claude Code, overnight session on branch `night`). The model wrote a small generator script (kept out of the repo) rather than hand-typing ~175 telemetry rows, then a check script that prints every beat next to the drone state and telemetry age.

Prompt (the session's instruction, verbatim from `overnight.md`):

> T02 scenario.json: follow PRD §10 exactly, including drone state, the battery swap, the unobserved 23:20->00:01 gap, malformed frame, injection frame, low-confidence frame, partial-attribute F150 frames.

plus TICKETS.md T02 ("drone `docked` until 11:50, `patrolling` with zone sequence that matches frames; main_gate NOT observed between 23:20 and 00:01 … malformed frame (23:15), injection frame (23:20), one low-confidence frame ("possibly someone near garage, hard to tell"), F150 frames with partial attributes ("F150 exits", "blue truck at garage")").

Design choices made while drafting:
- Telemetry every 5 min (exactly `gap_s`, so no false `telemetry_gap`), plus a reading at each frame time so frames are not stale except during the 23:35→23:52 link loss.
- Patrol zones are scheduled so coverage matches the story: garage is not patrolled while the F150 is parked there 17:45–18:25 (otherwise observed absence would close visit 2 before its exit frame); main gate is patrolled 22:40–23:15 while person_1 is there and not again until 00:01.
- The injection sentence is on a sign at the garage, so the frame itself would not trigger any rule and T15 can compare alert sets with and without it.
- Battery falls linearly 100 → 22 from 11:50 to 23:25, then 18 at 23:30, so `low_battery` first fires at 23:30.

Corrected after the first draft:
- The draft put the drone at `main_gate` at 00:00, which violates "unobserved 23:20 → 00:01". Changed 00:00 to `garage` and added a `main_gate` reading at 00:01 (same timestamp as the person_1 frame, which also exercises the telemetry-before-frame tie-break).

Still to do by a human: hand-verify every beat against PRD §10. The beat-check output is reproduced in `docs/OVERNIGHT_REPORT.md`.
