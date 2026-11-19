@echo off
rem Removes the "Diya background" logon task. Does not stop a Diya API that is
rem already running; close its console window or stop the process yourself.
setlocal
cd /d "%~dp0.."

schtasks /Query /TN "Diya background" >nul 2>&1
if errorlevel 1 (
    echo The "Diya background" task is not installed. Nothing to remove.
    exit /b 0
)

schtasks /End /TN "Diya background" >nul 2>&1
schtasks /Delete /TN "Diya background" /F
if errorlevel 1 (
    echo Could not remove the "Diya background" task. Check the message above.
    exit /b 1
)
echo Removed the "Diya background" task. A running Diya API is not stopped.
endlocal
