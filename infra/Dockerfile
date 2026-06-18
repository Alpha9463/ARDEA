# ARDEA API + pipeline image.
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# System libs for PDF/OCR/crawling (poppler for pdf2image, tesseract for OCR).
RUN apt-get update && apt-get install -y --no-install-recommends \
        poppler-utils \
        tesseract-ocr \
        libgl1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY configs ./configs
COPY data/fixtures ./data/fixtures

# Install with the extras a live API run needs (no GPU-only deps).
RUN pip install -e ".[extract,ocr,llm,api,store,graph,eval]"

# Crawl extra is opt-in (downloads a browser); enable in the live profile:
#   RUN pip install -e ".[crawl]" && playwright install --with-deps chromium

EXPOSE 8000
CMD ["uvicorn", "ardea.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
