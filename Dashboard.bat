@echo off
rem Oeffnet das Dashboard im Browser.
cd /d "%~dp0"
where uv >nul 2>nul
if errorlevel 1 (
  echo Das Programm "uv" fehlt. Bitte zuerst die Einrichtung im README ausfuehren.
  pause
  exit /b 1
)
uv run navigator dashboard
if errorlevel 1 pause
