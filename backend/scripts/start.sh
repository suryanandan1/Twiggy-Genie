#!/bin/sh
# Container start command: apply database migrations, then start the API.
set -e

echo "Applying database migrations..."
alembic upgrade head

# --proxy-headers: trust X-Forwarded-* only from the IPs listed in the
# FORWARDED_ALLOW_IPS environment variable (uvicorn reads it itself; it
# defaults to 127.0.0.1). Set it to your host's proxy IPs when deployed.
echo "Starting API server on port ${PORT:-8000}..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers
