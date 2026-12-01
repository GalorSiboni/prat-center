#!/bin/sh
set -eu

case "${APP_ORIGIN:-}" in
  https://*) ;;
  *) echo 'APP_ORIGIN must use HTTPS' >&2; exit 1 ;;
esac
if [ "${COOKIE_SECURE:-false}" != true ] || [ "${SIMULATOR_ENABLED:-false}" != false ]; then
  echo 'Use secure cookies and disable the simulator on Render' >&2
  exit 1
fi
if [ "${#ADMIN_PASSWORD}" -lt 12 ]; then
  echo 'A strong bootstrap administrator password is required' >&2
  exit 1
fi

alembic upgrade head
python -m app.seed
unset MIGRATION_DATABASE_URL ADMIN_PASSWORD
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-10000}" --no-access-log
