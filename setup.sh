#!/usr/bin/env bash
# Kredo developer setup (macOS / Linux / Git Bash).
# Run after `git clone` AND after every `git pull` - it is safe to run any number of times:
#
#     ./setup.sh
#
# 1. backend virtualenv + Python packages   2. backend/.env (created / completed, never overwritten)
# 3. database: created if missing, migrations applied, master data synced
# 4. frontend packages (npm ci, only when package-lock.json changed)        5. health check (python manage.py doctor)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
step() { printf '\n\033[36m==> %s\033[0m\n' "$1"; }
fail() { printf '\n\033[31mSETUP FAILED: %s\033[0m\n' "$1"; exit 1; }

step "Backend: Python virtualenv and packages"
if [ -x "$BACKEND/venv/bin/python" ]; then VPY="$BACKEND/venv/bin/python"
elif [ -x "$BACKEND/venv/Scripts/python.exe" ]; then VPY="$BACKEND/venv/Scripts/python.exe"
else
  PY=""
  for c in python3 python; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then PY="$c"; break; fi
  done
  [ -n "$PY" ] || fail "Python 3.11 or newer is required"
  "$PY" -m venv "$BACKEND/venv" || fail "could not create backend/venv"
  if [ -x "$BACKEND/venv/bin/python" ]; then VPY="$BACKEND/venv/bin/python"; else VPY="$BACKEND/venv/Scripts/python.exe"; fi
fi
"$VPY" -m pip install --disable-pip-version-check -q -r "$BACKEND/requirements.txt" || fail "pip install -r requirements.txt failed"

cd "$BACKEND"
step "Backend: backend/.env"
"$VPY" manage.py init-env || fail "could not create backend/.env"
step "Database: create if missing, apply migrations, sync master data"
"$VPY" manage.py db upgrade || fail "database setup failed - check that MySQL is running and the password in DATABASE_URL (backend/.env)"

step "Frontend: npm packages"
command -v npm >/dev/null 2>&1 || fail "Node.js 20.19+ (LTS) is required: https://nodejs.org/"
# `npm ci` installs exactly what package-lock.json lists and never rewrites it (a rewritten lockfile makes the
# next `git pull` fail with "Your local changes would be overwritten"). It only runs when something changed.
if (cd "$BACKEND" && "$VPY" -c "import devtools, sys; sys.exit(0 if devtools.frontend_needs_install() else 1)"); then
  (cd "$FRONTEND" && npm ci --no-audit --no-fund) || fail "npm ci failed (if a file is in use, stop 'npm run dev' and run the setup again)"
else
  echo "Frontend packages already match package-lock.json."
fi

step "Health check"
cd "$BACKEND" && "$VPY" manage.py doctor || fail "the health check found problems (see above)"

printf '\n\033[32mReady. Start the app in two terminals:\033[0m\n'
echo "  cd backend && venv/bin/python app.py     # API  http://127.0.0.1:5050  (docs: /v1/doc)   [Windows: venv\\Scripts\\python app.py]"
echo "  cd frontend && npm run dev                # app  http://localhost:3000"
