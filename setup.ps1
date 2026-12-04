# Kredo developer setup (Windows / PowerShell 5.1+).
# Run after `git clone` AND after every `git pull` - it is safe to run any number of times:
#
#     powershell -ExecutionPolicy Bypass -File .\setup.ps1
#
# 1. backend virtualenv + Python packages (requirements.txt)
# 2. backend/.env      - created on first run (secrets generated, MySQL password asked);
#                        after a pull, new settings are added - your values are never changed
# 3. database          - created if missing, migrations applied, master data synced
# 4. frontend packages - npm ci (only when package-lock.json changed)
# 5. health check      - python manage.py doctor

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'

function Step($text) { Write-Host "`n==> $text" -ForegroundColor Cyan }
function Fail($text) { Write-Host "`nSETUP FAILED: $text" -ForegroundColor Red; exit 1 }

# --- Python -------------------------------------------------------------------
Step 'Backend: Python virtualenv and packages'
$venvPy = Join-Path $backend 'venv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) {
    $py = $null
    foreach ($candidate in @('py -3', 'python', 'python3')) {
        $exe, $arg = $candidate.Split(' ', 2)
        if (Get-Command $exe -ErrorAction SilentlyContinue) {
            $ver = & $exe $arg -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
            if ($ver -and [version]$ver -ge [version]'3.11') { $py = $candidate; break }
        }
    }
    if (-not $py) { Fail 'Python 3.11 or newer is required (https://www.python.org/downloads/).' }
    $exe, $arg = $py.Split(' ', 2)
    & $exe $arg -m venv (Join-Path $backend 'venv')
    if ($LASTEXITCODE -ne 0) { Fail 'could not create backend\venv' }
}
& $venvPy -m pip install --disable-pip-version-check -q -r (Join-Path $backend 'requirements.txt')
if ($LASTEXITCODE -ne 0) { Fail 'pip install -r requirements.txt failed (see the message above).' }

# --- .env and database --------------------------------------------------------
Push-Location $backend
try {
    Step 'Backend: backend\.env'
    & $venvPy manage.py init-env
    if ($LASTEXITCODE -ne 0) { Fail 'could not create backend\.env' }

    Step 'Database: create if missing, apply migrations, sync master data'
    & $venvPy manage.py db upgrade
    if ($LASTEXITCODE -ne 0) { Fail 'database setup failed - check that MySQL is running and the password in DATABASE_URL (backend\.env).' }
} finally { Pop-Location }

# --- frontend -----------------------------------------------------------------
Step 'Frontend: npm packages'
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { Fail 'Node.js 20.19+ (LTS) is required: https://nodejs.org/' }
# `npm ci` installs exactly what package-lock.json lists and never rewrites it (a rewritten lockfile makes the
# next `git pull` fail with "Your local changes would be overwritten"). It only runs when something changed.
Push-Location $backend
try { & $venvPy -c "import devtools, sys; sys.exit(0 if devtools.frontend_needs_install() else 1)"; $needNpm = ($LASTEXITCODE -eq 0) }
finally { Pop-Location }
if ($needNpm) {
    Push-Location $frontend
    try {
        npm ci --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { Fail 'npm ci failed (see the message above). If it says a file is in use (EPERM), stop "npm run dev" and run the setup again.' }
    } finally { Pop-Location }
} else { Write-Host 'Frontend packages already match package-lock.json.' }

# --- health check -------------------------------------------------------------
Step 'Health check'
Push-Location $backend
try { & $venvPy manage.py doctor } finally { Pop-Location }
if ($LASTEXITCODE -ne 0) { Fail 'the health check found problems (see above).' }

Write-Host "`nReady. Start the app in two terminals:" -ForegroundColor Green
Write-Host '  cd backend;  .\venv\Scripts\python app.py      # API  http://127.0.0.1:5050  (docs: /v1/doc)'
Write-Host '  cd frontend; npm run dev                       # app  http://localhost:3000'
