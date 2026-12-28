@echo off
rem Laedt neue Daten, rechnet die Empfehlung und oeffnet den Monatsbericht.
cd /d "%~dp0"
where uv >nul 2>nul
if errorlevel 1 (
  echo Das Programm "uv" fehlt. Bitte zuerst die Einrichtung im README ausfuehren.
  pause
  exit /b 1
)
echo Der Monatslauf dauert einige Minuten. Dieses Fenster bitte offen lassen.
uv run navigator monthly
if errorlevel 1 echo Es gab Fehler. Einzelheiten stehen oben und im Monatsbericht.
if exist "reports\monthly_latest.html" start "" "reports\monthly_latest.html"
pause
