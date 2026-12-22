FROM node:20-slim AS web
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ .
RUN npx tsc --noEmit && npx vite build --outDir /static

FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ .
# api.py serves BACKEND/"static" and BACKEND is /app here
COPY --from=web /static ./static

ENV PORT=8000
CMD uvicorn app.api:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers --forwarded-allow-ips='*'
