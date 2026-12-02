# Docutago Web – ein Image für web und worker (lokal und Server)
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    TZ=Europe/Berlin \
    INFISICAL_DISABLE_UPDATE_CHECK=true

# tzdata: damit TZ=Europe/Berlin im Container wirkt (date.today() im Qualitago-Code)
# Infisical-CLI: holt beim Start die Geheimnisse (deploy/mit-infisical.sh)
RUN apt-get update \
    && apt-get install -y --no-install-recommends bash curl ca-certificates tzdata \
    && curl -1sLf 'https://artifacts-cli.infisical.com/setup.deb.sh' | bash \
    && apt-get update \
    && apt-get install -y --no-install-recommends infisical \
    && rm -rf /var/lib/apt/lists/*
COPY deploy/mit-infisical.sh /usr/local/bin/mit-infisical
RUN chmod 755 /usr/local/bin/mit-infisical

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt \
    && useradd --create-home --uid 1000 docutago

COPY --chown=docutago:docutago core /app/core
COPY --chown=docutago:docutago web /app/web
USER docutago

ENTRYPOINT ["mit-infisical"]
CMD ["uvicorn", "web.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
