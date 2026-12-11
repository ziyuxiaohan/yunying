FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/backend
WORKDIR /app
COPY backend/requirements.lock /tmp/requirements.lock
RUN pip install --no-cache-dir -r /tmp/requirements.lock
COPY backend /app/backend
COPY scripts /app/scripts
RUN pip install --no-cache-dir --no-deps /app/backend && groupadd -g 10001 linlin && useradd -u 10001 -g linlin -M linlin && mkdir -p /app/.secrets/application && chown -R linlin:linlin /app/.secrets
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
