@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo   Wettsyndikat - Installation
echo ============================================================
echo.

set "PY="
for %%V in (3.12 3.13 3.11 3.14) do (
  if not defined PY (
    py -%%V --version >nul 2>nul && set "PY=py -%%V"
  )
)
if not defined PY (
  echo Python wurde nicht gefunden.
  echo Bitte Python 3.12 von https://www.python.org/downloads/ installieren
  echo und dabei den Haken "Add python.exe to PATH" setzen. Danach diese Datei erneut starten.
  pause
  exit /b 1
)
echo Verwende: %PY%
%PY% --version

if not exist ".venv\Scripts\python.exe" (
  echo Lege die Programmumgebung an ...
  %PY% -m venv .venv || (echo Fehler beim Anlegen der Umgebung. & pause & exit /b 1)
)

echo Installiere die benoetigten Python-Pakete (dauert ein bis zwei Minuten) ...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo Fehler bei der Installation. & pause & exit /b 1)

echo.
echo Richte die KI-Bruecke ein (Claude, ChatGPT, Gemini ueber lokale Logins) ...
where node >nul 2>nul
if errorlevel 1 (
  echo Node.js wurde nicht gefunden. Bitte Node.js LTS von https://nodejs.org installieren
  echo und diese Datei danach erneut starten.
  pause
  exit /b 1
)
pushd bridge
call npm install --no-fund --no-audit || (echo Fehler bei der Installation der KI-Bruecke. & popd & pause & exit /b 1)
popd

echo.
echo ============================================================
echo   Fertig! Naechste Schritte:
echo   1. Einmalig anmelden: Claude Code, ChatGPT (Codex) und
echo      Antigravity (Google) - siehe README, Abschnitt 3
echo   2. chrome_starten.bat doppelklicken und einmalig bei tipico.de einloggen
echo   3. start.bat doppelklicken
echo ============================================================
pause
