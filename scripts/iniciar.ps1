# Levanta Ollama (si no esta corriendo), el backend (puerto 8000) y la interfaz (puerto 5173).
# Uso (PowerShell, desde la raiz del repositorio):  .\scripts\iniciar.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')

$py = if (Test-Path .\.venv\Scripts\python.exe) { ".\.venv\Scripts\python.exe" } else { "python" }

# 1) claves aleatorias solo para este equipo (el archivo .env nunca se sube a Git)
if (-not (Test-Path .env)) { & $py scripts\crear_env.py }

# 2) LLM local
if (-not (Get-Process ollama -ErrorAction SilentlyContinue)) { Start-Process ollama -ArgumentList "serve" -WindowStyle Hidden; Start-Sleep 3 }

# 3) interfaz: dependencias la primera vez
if (-not (Test-Path frontend\node_modules)) { Push-Location frontend; npm install; Pop-Location }

# 4) backend y frontend
Start-Process $py -ArgumentList "-m","uvicorn","backend.app.main:app","--host","127.0.0.1","--port","8000" -WindowStyle Minimized
Push-Location frontend
Start-Process npm.cmd -ArgumentList "run","dev","--","--host","127.0.0.1" -WindowStyle Minimized
Pop-Location

Write-Host "Interfaz: http://127.0.0.1:5173   |   API y documentacion: http://127.0.0.1:8000/docs"
Write-Host "La clave de acceso es APP_API_KEY dentro del archivo .env (no la compartas)."
