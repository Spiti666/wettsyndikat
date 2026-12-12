' Wettsyndikat-Autostart: startet den Wettsyndikat-Chrome und die App unsichtbar (ohne Konsolenfenster).
' Wird von autostart_einrichten.bat in den Windows-Autostart gelegt.
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
ordner = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = ordner
sh.Run """" & ordner & "\chrome_starten.bat""", 0, True
WScript.Sleep 8000
sh.Run """" & ordner & "\.venv\Scripts\pythonw.exe"" -B -m wettsyndikat.betrieb --ohne-browser", 0, False
