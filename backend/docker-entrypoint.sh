#!/bin/sh
# Container start-up: wait for MySQL, bring the schema up to date (Alembic) and sync master data
# and the Admin / Support accounts from the environment, then serve the API.
set -e

echo "[entrypoint] waiting for the database..."
python - <<'PY'
import sys, time
from sqlalchemy import create_engine, text
from portal.settings import config

url = config['SQLALCHEMY_DATABASE_URI']
for attempt in range(60):
    try:
        with create_engine(url, pool_pre_ping=True).connect() as c:
            c.execute(text('SELECT 1'))
        print('[entrypoint] database is reachable')
        sys.exit(0)
    except Exception as e:
        print(f'[entrypoint] database not ready ({e.__class__.__name__}), retrying...')
        time.sleep(2)
sys.exit('[entrypoint] database unreachable after 120s')
PY

python manage.py db upgrade

# Only the bundled nginx can reach this port, and it overwrites X-Forwarded-For: trust its X-Forwarded-* headers so client IPs (rate limits, audit) are real.
# One worker keeps in-memory rate limits consistent; set RATELIMIT_STORAGE_URI=redis://… before scaling.
exec uvicorn app:app --host 0.0.0.0 --port 5050 \
  --proxy-headers --forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-*}" \
  --workers "${UVICORN_WORKERS:-1}"
