# CLAUDE.md

Drone Security Analyst Agent. Spec: @docs/PRD.md. Design: @docs/ARCHITECTURE.md. Work queue: @TICKETS.md.

## Commands
- `make test` — pytest, must pass before any ticket is done
- `make demo` — CLI run of data/scenario.json
- `make api` / `make web` / `make eval`
- `ruff check backend/` before commit

## Hard rules
- Work on ONE ticket at a time. Touch only files that ticket names. If you need to change another file, stop and say why.
- Rules decide alerts. No LLM output may create, delay, suppress or change severity of an alert.
- Every AI node has a deterministic fallback returning the same Pydantic type.
- No `datetime.now()` / `time.time()` in `backend/app/`. Time comes from the injected Clock.
- Store datetimes as UTC ISO strings. Render in property timezone.
- Severity is compared by rank, never by string.
- Raw frame description is passed only to Perception. Query tools and later prompts get structured fields only.
- No network in tests. Use StubLLM and SimClock.
- No new dependencies without saying why. No ORM, no extra frameworks.
- Prefer the simplest code that passes the ticket's tests. No speculative abstractions.
## Simplicity rules (highest priority after correctness)
- Write the least code that makes the ticket's tests pass. Nothing for "later".
- Functions over classes. A class only when it holds state (Tracker, AlertManager, SimClock).
- No abstract base classes, factories, registries, plugin systems, or dependency-injection frameworks.
- No new file unless the ticket names it. No utils.py / helpers.py / base.py.
- No new dependency unless the ticket needs it; ask first and say why.
- No config option unless a rule or test uses it.
- No defensive try/except except at the LLM boundary and input validation.
- No logging framework setup beyond stdlib logging.
- Target: any single function < 40 lines, any module < 250 lines. If over, say so; don't split preemptively.
- If two approaches work, pick the one with fewer lines and fewer concepts, and say which you rejected.
- Before finishing, re-read your diff and delete anything the tests don't need.

## Ticket workflow
1. Read the ticket in TICKETS.md. Propose a short plan (files, functions, tests). Wait for approval.
2. Write the tests named in the ticket first; confirm they fail.
3. Implement until `make test` passes.
4. Append 2–4 lines to docs/DECISIONS.md: decision, alternative rejected, why.
5. Summarise what changed and anything deferred. Do not commit; the human commits.
