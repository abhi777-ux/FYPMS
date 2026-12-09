#!/usr/bin/env bash
set -e
python manage.py init-db
if [ "${FYPMS_SEED_DEMO:-0}" = "1" ]; then
  python manage.py seed-demo
fi
exec gunicorn run:app --bind 0.0.0.0:${PORT:-5000} --workers 2 --threads 2 --timeout 60
