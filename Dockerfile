FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080 \
    AGENT_DATA_DIR=/tmp/data AGENT_LOG_DIR=/tmp/logs TELEMETRY_STDERR=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY meeting_action_agent/ meeting_action_agent/

# Non-root user
RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

# ADK API server; sessions in SQLite (swap for Cloud SQL via --session_service_uri in prod).
CMD ["sh", "-c", "adk api_server --host 0.0.0.0 --port ${PORT} --session_service_uri sqlite:///${AGENT_DATA_DIR}/sessions.db ."]
