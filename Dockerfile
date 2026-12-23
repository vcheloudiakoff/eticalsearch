# Image commune aux imports et à l'API.
FROM python:3.13-slim
# Reconnaissance de texte des PDF scannés de l'INPI (eticalsearch/inpi/ocr.py,
# décidé le 22/12/2026) : Tesseract 5 de Debian trixie avec le français, et
# pdftoppm (poppler-utils) pour rendre les pages en image.
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra poppler-utils tzdata \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml ./
COPY eticalsearch ./eticalsearch
RUN pip install --no-cache-dir .
COPY config ./config
COPY web ./web
ENV ETICALSEARCH_RACINE=/app \
    PYTHONUNBUFFERED=1
