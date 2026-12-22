#!/bin/sh
set -eu
umask 077
APP_PORT="${APP_PORT:-23333}"
# Local runs write a preview by default. The image sets HOSTS_PATH explicitly.
if [ -z "${HOSTS_PATH:-}" ]; then
  BIND_HOST="${APP_HOST:-127.0.0.1}"
else
  BIND_HOST="${APP_HOST:-0.0.0.0}"
fi
exec python -m uvicorn app.main:app --host "$BIND_HOST" --port "$APP_PORT" --workers 1 --no-access-log
