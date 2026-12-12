@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Richte den Autostart ein: Nach jeder Windows-Anmeldung starten der Wettsyndikat-Chrome
echo und die App unsichtbar im Hintergrund (Oberflaeche: http://127.0.0.1:8765).
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup')+'\Wettsyndikat.lnk'); $s.TargetPath='wscript.exe'; $s.Arguments='\"%~dp0autostart.vbs\"'; $s.WorkingDirectory='%~dp0'; $s.Description='Wettsyndikat Autostart'; $s.Save()"
if errorlevel 1 (echo Fehler beim Einrichten. & pause & exit /b 1)
echo.
echo Fertig. Wichtig fuer den Betrieb ohne Sie:
echo  - Den PC und die angemeldete Windows-Sitzung weiterlaufen lassen.
echo  - Der Zeitplan prueft die offiziellen Startelfen auch bei ausgeschaltetem Autopilot.
echo  - Bei manueller Wettentscheidung den Autopilot ausgeschaltet lassen.
echo Entfernen: autostart_entfernen.bat
pause
