# Backend image (API and worker share it). Build context: project root.
#   docker build -f docker/backend.Dockerfile -t pri-backend .
#   docker build -f docker/backend.Dockerfile --build-arg INSTALL_ML=false -t pri-backend:slim .
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/models

ARG INSTALL_ML=true

WORKDIR /app
COPY backend/requirements.txt backend/requirements-ml.txt backend/
RUN pip install -r backend/requirements.txt \
 && if [ "$INSTALL_ML" = "true" ]; then \
      pip install torch --index-url https://download.pytorch.org/whl/cpu && \
      pip install -r backend/requirements-ml.txt ; \
    fi

COPY backend/ backend/
COPY configs/ configs/
COPY evaluation/datasets/ evaluation/datasets/

RUN useradd --create-home --uid 10001 app \
 && mkdir -p /app/data /models \
 && chown -R app:app /app/data /models
USER app

WORKDIR /app/backend
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health').status==200 else 1)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
