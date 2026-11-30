# Docutago Web – ein Image für web und worker
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    TZ=Europe/Berlin

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt \
    && useradd --create-home --uid 1000 docutago

COPY --chown=docutago:docutago web /app/web
USER docutago

CMD ["uvicorn", "web.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
