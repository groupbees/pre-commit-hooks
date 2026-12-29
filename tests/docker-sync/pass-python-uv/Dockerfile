FROM ghcr.io/astral-sh/uv:0.14.0-python3.13-bookworm-slim AS builder
RUN echo build

FROM python:3.13-slim-bookworm AS runtime
COPY --from=builder /app /app
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/
