@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Richte den Autostart ein: Nach jeder Windows-Anmeldung starten der Wettsyndikat-Chrome
echo und die App unsichtbar im Hintergrund (Oberflaeche: http://127.0.0.1:8765).
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup')+'\Wettsyndikat.lnk'); $s.TargetPath='wscript.exe'; $s.Arguments='\"%~dp0autostart.vbs\"'; $s.WorkingDirectory='%~dp0'; $s.Description='Wettsyndikat Autostart'; $s.Save()"
if errorlevel 1 (echo Fehler beim Einrichten. & pause & exit /b 1)
echo.
echo Fertig. Wichtig fuer den Betrieb ohne Sie:
echo  - Energieoptionen: "Energie sparen / Ruhezustand" auf NIE stellen, sonst schlaeft der PC ein.
echo  - Bei tipico.de im Wettsyndikat-Chrome mit "Angemeldet bleiben" einloggen.
echo  - Autopilot in der Oberflaeche einschalten (Einstellungen - Autopilot).
echo Entfernen: autostart_entfernen.bat
pause
