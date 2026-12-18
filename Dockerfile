# Image commune aux imports et à l'API.
FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml ./
COPY eticalsearch ./eticalsearch
RUN pip install --no-cache-dir .
COPY config ./config
COPY web ./web
ENV ETICALSEARCH_RACINE=/app \
    PYTHONUNBUFFERED=1
