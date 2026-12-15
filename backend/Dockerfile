# PULSE backend (FastAPI + P1). Build from the repository root:  docker build -f backend/Dockerfile .
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv
COPY backend/requirements.txt backend/requirements.txt
COPY PULSE-P1-DATA-ENGINEERING/requirements.txt PULSE-P1-DATA-ENGINEERING/requirements.txt
RUN pip install -r backend/requirements.txt -r PULSE-P1-DATA-ENGINEERING/requirements.txt gunicorn==23.0.0
COPY PULSE-P1-DATA-ENGINEERING PULSE-P1-DATA-ENGINEERING
COPY backend backend
RUN useradd --create-home --uid 10001 pulse && chown -R pulse /srv
USER pulse
WORKDIR /srv/backend
ENV PULSE_P1_DIR=/srv/PULSE-P1-DATA-ENGINEERING
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health').status==200 else 1)"
# Migrations run explicitly (see DEPLOYMENT.md); the server never alters the schema on start.
CMD ["gunicorn", "app.main:app_factory()", "-k", "uvicorn.workers.UvicornWorker", "-w", "1", "-b", "0.0.0.0:8000", "--access-logfile", "-", "--forwarded-allow-ips", "*"]
