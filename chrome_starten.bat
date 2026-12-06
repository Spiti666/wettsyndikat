@echo off
chcp 65001 >nul
rem ------------------------------------------------------------------
rem  Startet Google Chrome so, dass sich das Wettsyndikat verbinden kann.
rem  Es wird ein EIGENES Chrome-Profil benutzt (Chrome erlaubt die
rem  Fernsteuerung seit Version 136 nicht mehr mit dem Standardprofil).
rem  Logins in diesem Profil bleiben gespeichert - einloggen also nur einmal.
rem  Die App selbst speichert keine Passwoerter.
rem ------------------------------------------------------------------
set "PROFIL=%LOCALAPPDATA%\Wettsyndikat\ChromeProfil"
set "CHROME=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" set "CHROME=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" set "CHROME=%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" (
  echo Google Chrome wurde nicht gefunden. Bitte Chrome installieren: https://www.google.com/chrome/
  pause
  exit /b 1
)

set "SEITEN=about:blank"
if not exist "%PROFIL%" (
  echo Erster Start: Es oeffnen sich die vier Seiten zum Einloggen.
  set "SEITEN=https://claude.ai https://chatgpt.com https://gemini.google.com https://sports.tipico.de/de/"
)

echo Starte Chrome fuer das Wettsyndikat (Fernsteuerung nur lokal, Port 9222) ...
start "" "%CHROME%" --remote-debugging-port=9222 --user-data-dir="%PROFIL%" --no-first-run --no-default-browser-check %SEITEN%
echo.
echo Dieses Chrome-Fenster bitte offen lassen, solange die App arbeitet.
timeout /t 5 >nul
