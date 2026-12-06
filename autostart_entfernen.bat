@echo off
chcp 65001 >nul
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Wettsyndikat.lnk" 2>nul
echo Autostart entfernt.
pause
