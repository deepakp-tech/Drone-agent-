PY := $(if $(wildcard .venv/bin/python),$(CURDIR)/.venv/bin/python,python3)

.PHONY: test demo api

test:
	cd backend && $(PY) -m pytest -q

demo:
	cd backend && $(PY) -m app.cli run data/scenario.json
	cd backend && $(PY) -m app.cli ask "What objects were in the video?"
	cd backend && $(PY) -m app.cli ask "How many times did the truck come in?"
	cd backend && $(PY) -m app.cli ask "Show all truck events"
	cd backend && $(PY) -m app.cli ask "Did a helicopter land?"

api:
	cd backend && $(PY) -m uvicorn app.api:app --reload --port 8000
