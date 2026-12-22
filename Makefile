PY := $(if $(wildcard .venv/bin/python),$(CURDIR)/.venv/bin/python,python3)

.PHONY: test demo api cache eval web build-web

# built frontend; api.py serves it, so test/api build it once if missing
STATIC_INDEX := backend/static/index.html

test: $(STATIC_INDEX)
	cd backend && $(PY) -m pytest -q

demo:
	cd backend && $(PY) -m app.cli run data/scenario.json
	cd backend && $(PY) -m app.cli ask "What objects were in the video?"
	cd backend && $(PY) -m app.cli ask "How many times did the truck come in?"
	cd backend && $(PY) -m app.cli ask "Show all truck events"
	cd backend && $(PY) -m app.cli ask "Did a helicopter land?"

cache:  # real LLM, needs GROQ_API_KEY in .env; writes backend/data/llm_cache.json (scenario + suggested questions)
	cd backend && $(PY) -m app.cli run --llm --write-cache

eval:  # live LLM, cache first, at most 60 live calls (--budget N); `make eval EVAL_ARGS=--offline` = cache only
	cd backend && $(PY) -m app.eval $(EVAL_ARGS)

api: $(STATIC_INDEX)  # run `make build-web` after frontend changes (or use `make web`)
	cd backend && $(PY) -m uvicorn app.api:app --reload --port 8000

web:  # vite dev server on :5173, proxies API paths to :8000 (run `make api` alongside)
	cd frontend && npm install && npm run dev

build-web:  # writes backend/static (git-ignored; Docker builds it in its node stage)
	cd frontend && npm ci && npm run build

$(STATIC_INDEX):
	$(MAKE) build-web
