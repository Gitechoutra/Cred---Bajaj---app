# Runs Kredo so a phone on the same Wi-Fi can use the test app. Close this window to stop.
$root = Split-Path $PSScriptRoot -Parent
function Test-Backend { try { (Invoke-WebRequest "http://127.0.0.1:5050/v1/health" -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200 } catch { $false } }

if (-not (Test-Backend)) {
  Write-Host "Starting Kredo..."
  $env:PYTHONUTF8 = "1"
  Start-Process -FilePath "$root\backend\venv\Scripts\python.exe" -ArgumentList "app.py" -WorkingDirectory "$root\backend" -WindowStyle Minimized
  for ($i = 0; $i -lt 30 -and -not (Test-Backend); $i++) { Start-Sleep 2 }
  if (-not (Test-Backend)) { Write-Host "Kredo's backend did not start. Is MySQL running?" -ForegroundColor Red; Read-Host "Press Enter to close"; exit 1 }
}
if (-not (Test-Path "$root\frontend\dist\index.html")) { Push-Location "$root\frontend"; npx vite build; Pop-Location }
node "$PSScriptRoot\phone-server\server.mjs"
Read-Host "Stopped. Press Enter to close"
