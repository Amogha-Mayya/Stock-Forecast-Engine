# API + dashboard in one container. Research project. Not investment advice.
FROM node:22-slim AS web
WORKDIR /app
COPY reports/dashboard reports/dashboard
COPY web/package.json web/package-lock.json web/
RUN cd web && npm ci
COPY web web
RUN cd web && npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src src
COPY config config
RUN uv sync --locked --no-dev
COPY reports reports
COPY live live
COPY --from=web /app/web/dist web/dist
EXPOSE 8000
CMD ["uv", "run", "--no-dev", "uvicorn", "nifty.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
