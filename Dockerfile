# Image commune aux imports (et à l'API à partir du point 4 de l'étape 1).
FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml ./
COPY eticalsearch ./eticalsearch
RUN pip install --no-cache-dir .
ENV ETICALSEARCH_RACINE=/app \
    PYTHONUNBUFFERED=1
