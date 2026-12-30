# Portfolio 2 — Project 6: Google Cloud Run Dockerfile
# Approved runtime: asia-south1 (Mumbai), 1 vCPU, 512 MiB, min=0, max=1, timeout=900s,
# instance-based billing, keyless runtime service account (ADC — zero JSON keys baked in).
#
# NOTE ON EXTERNAL RUNTIME ASSETS:
# At deploy time, the Cloud Build context must also include (outside secret files):
#   - Project 0 enterprise Markdown + structured/*.json folders -> /app/enterprise_docs/<slug>/
#   - Projects 1-5 machine-readable runtime specs (13 files)    -> /app/specs/
# Set ENTERPRISE_DOCS_ROOT=/app/enterprise_docs and SPECS_ROOT=/app/specs (configured below).
# Never copy .env, .streamlit/secrets.toml, runtime/*.sqlite, raw CSVs, or private PDFs into the image.

FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_ENV=hosted \
    PORT=8080 \
    ENTERPRISE_DOCS_ROOT=/app/enterprise_docs \
    SPECS_ROOT=/app/specs

# Create a dedicated non-root runtime user
RUN groupadd --system appgroup && useradd --system --gid appgroup --create-home appuser

WORKDIR /app

# Install Python dependencies first for optimal Docker layer caching
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# Copy Project 6 application source (filtered strictly by .dockerignore)
COPY --chown=appuser:appgroup . /app

# Ensure Streamlit config directory is readable by non-root user
RUN chown -R appuser:appgroup /app

USER appuser

EXPOSE 8080

# Streamlit startup tuned for Cloud Run WebSocket proxy compatibility:
# - Binds 0.0.0.0:8080 (Cloud Run PORT)
# - Headless mode with usage stats disabled
# - WebSocket compression disabled to avoid Cloud Run proxy friction
# - CORS disabled for Cloud Run HTTPS termination while keeping XSRF protection enabled
CMD ["streamlit", "run", "app.py", \
     "--server.port=8080", \
     "--server.address=0.0.0.0", \
     "--server.headless=true", \
     "--server.enableCORS=false", \
     "--server.enableXsrfProtection=true", \
     "--server.enableWebsocketCompression=false", \
     "--browser.gatherUsageStats=false"]
