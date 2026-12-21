PY := $(if $(wildcard .venv/bin/python),$(CURDIR)/.venv/bin/python,python3)

.PHONY: test demo api

test:
	cd backend && $(PY) -m pytest -q

# The CLI arrives in T06; until then this target fails.
demo:
	cd backend && $(PY) -m app.cli run data/scenario.json

api:
	cd backend && $(PY) -m uvicorn app.api:app --reload --port 8000
