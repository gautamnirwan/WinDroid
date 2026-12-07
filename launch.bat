@echo off
cd /d "%~dp0"
if exist "DroidDesk-Portable\DroidDesk.exe" (
    start "" "DroidDesk-Portable\DroidDesk.exe" %*
) else if exist "C:\antigravity\DroidDesk-Portable\DroidDesk.exe" (
    start "" "C:\antigravity\DroidDesk-Portable\DroidDesk.exe" %*
) else (
    start "" pythonw -m droiddesk %*
)
