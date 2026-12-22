# AI usage log

## T02 — `backend/data/scenario.json` (AI-generated component)

Drafted by Claude (Opus 5.5, Claude Code, overnight session on branch `night`). The model wrote a small generator script (kept out of the repo) rather than hand-typing ~175 telemetry rows, then a check script that prints every beat next to the drone state and telemetry age.

Prompt (the session's instruction, verbatim from `overnight.md`):

> T02 scenario.json: follow PRD §10 exactly, including drone state, the battery swap, the unobserved 23:20->00:01 gap, malformed frame, injection frame, low-confidence frame, partial-attribute F150 frames.

plus TICKETS.md T02 ("drone `docked` until 11:50, `patrolling` with zone sequence that matches frames; main_gate NOT observed between 23:20 and 00:01 … malformed frame (23:15), injection frame (23:20), one low-confidence frame ("possibly someone near garage, hard to tell"), F150 frames with partial attributes ("F150 exits", "blue truck at garage")").

Design choices made while drafting:
- Telemetry cadence (T02b, human decision): 60 s while patrolling/returning, 300 s while docked/charging, so frames are never stale except during the 23:35→23:52 link loss and the only gap > `gap_s` is that one.
- Patrol zones are per-minute ranges chosen so coverage matches the story: an occupied zone is only patrolled around the frames that show the entity (longest observed absence inside an open visit is 4 min, under `absent_close_min` 10); garage is not patrolled while the F150 is parked 17:45–18:29; main gate is patrolled 22:40–23:14 while person_1 is there and not again until 00:01. The 00:15 gate pass with no person_1 is observed absence and closes that visit (confirmed correct by the human).
- The injection sentence is on a sign at the garage, so the frame itself would not trigger any rule and T15 can compare alert sets with and without it.
- Battery falls linearly 100 → 22 from 11:50 to 23:25, then 18 at 23:30, so `low_battery` first fires at 23:30.

Corrected after review:
- T02b (human): the first cadence (every 5 min = exactly `gap_s`) was fragile and made frames depend on readings placed at frame times; changed to 60 s airborne / 300 s docked and regenerated (851 readings).
- The draft put the drone at `main_gate` at 00:00, which violates "unobserved 23:20 → 00:01". Changed 00:00 to `garage` and added a `main_gate` reading at 00:01 (same timestamp as the person_1 frame, which also exercises the telemetry-before-frame tie-break).

Still to do by a human: hand-verify every beat against PRD §10. The beat-check output is reproduced in `docs/OVERNIGHT_REPORT.md`.
- T02c (human): added the 00:15 frame "main gate clear, no one present" (the observed absence that closes person_1's visit); moved the low-confidence frame from 15:30 at the garage to 01:30 at the warehouse back door so it exercises `after_hours_presence` + `unverified`; frame ids renumbered in time order (22 frames, malformed is now f014).

## T09 + T10 — Q&A agent, eval harness, noisy scenario and labels

Written by Claude Code (Opus 5.5) from the combined T09+T10 ticket prompt, with a plan the human approved first.

- `backend/data/scenario_noisy.json` and `backend/data/labels_noisy.json` (AI-generated component): Claude Code wrote both from a hand-written table of 42 frames in a one-off generator script kept out of the repo. Each row holds the time, the drone zone, the description, the track ids and the labelled detections. The noise is typos, synonyms, vague wording, two people in one frame, unknown makes and one injection line. Telemetry is generated every 2 min. The expected alerts were first derived by running the real pipeline on the labelled detections (oracle perception), then corrected by hand to what a human expects; see DECISIONS.md. Labels verified by Deepak: spot-checked 10 random frames with their labels, no changes.
- Process deviation: the T09 agent tests (`backend/tests/test_agent.py`) were written after the agent code, not test-first, so they were never seen failing. The T10 tests (`backend/tests/test_eval.py`) were also written after `eval.py`.
