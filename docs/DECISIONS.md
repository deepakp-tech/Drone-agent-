## T00b — skeleton
- Deps stay in `backend/requirements.txt` (already pinned); `backend/pyproject.toml` holds only pytest config. Rejected: moving deps into pyproject — two sources of truth.
- `index.html` lives in `backend/static/` and is served by `FileResponse` at `/`. Rejected: `StaticFiles` mount — not needed for one file until the frontend build lands (T08/T11).
- Dockerfile copies only `backend/`, so no `.dockerignore` is needed. Shell-form `CMD` so `$PORT` expands; one uvicorn worker.
- Makefile uses `.venv/bin/python` when present, else `python3`. `make demo` is wired but fails until the CLI exists (T06).

