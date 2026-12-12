@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Bitte zuerst installieren.bat ausfuehren.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -B -m wettsyndikat.betrieb
