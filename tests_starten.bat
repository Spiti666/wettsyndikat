@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Abnahmetests 1-5 (automatisch). Dauer: etwa 5-6 Minuten, Google Chrome wird unsichtbar gestartet.
".venv\Scripts\python.exe" -m pytest -v
pause
