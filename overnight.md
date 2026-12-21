Work through T00b, T01, T02 from @TICKETS.md in order, following @CLAUDE.md
(especially the Simplicity rules) and @docs/ARCHITECTURE.md.

T00b = T00 minus the doc patch and deploy: pyproject/requirements, Makefile
(test, demo, api), backend/app/api.py with GET /health, static index.html at /,
Dockerfile (1 uvicorn worker, $PORT), test for /health.

For each ticket:
1. Write the plan to docs/plans/T0X.md (files, functions, tests, estimated lines).
2. Write tests first, then implement the minimum to pass.
3. Run `make test`. All tests must pass before moving on.
4. Self-review against the Simplicity rules; delete anything unneeded.
5. Append to docs/DECISIONS.md.
6. git add -A && git commit -m "T0X: <summary>"

Rules:
- Do not install packages. If one is missing, write it to docs/BLOCKERS.md and work around it or skip.
- If a ticket's tests can't pass after 3 attempts, commit what you have with message
  "T0X: WIP - <reason>", log it in docs/BLOCKERS.md, and STOP. Do not start the next ticket.
- Do not edit docs/PRD.md or docs/ARCHITECTURE.md. If the spec seems wrong, log it in BLOCKERS.md.
- T02 scenario.json: follow PRD §10 exactly, including drone state, the battery swap, the
  unobserved 23:20->00:01 gap, malformed frame, injection frame, low-confidence frame,
  partial-attribute F150 frames.
- Finish by writing docs/OVERNIGHT_REPORT.md: what's done, test count, blockers, anything you doubt.