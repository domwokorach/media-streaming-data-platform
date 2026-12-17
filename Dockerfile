FROM python:3.15-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080
WORKDIR /app
COPY pyproject.toml ./
COPY services ./services
COPY pipelines ./pipelines
COPY dashboard/web ./dashboard/web
RUN pip install --no-cache-dir '.[cloud]' && useradd --create-home --uid 10001 appuser && mkdir -p /app/var && chown appuser:appuser /app/var
USER appuser
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn services.ingestion.main:app --host 0.0.0.0 --port ${PORT}"]
