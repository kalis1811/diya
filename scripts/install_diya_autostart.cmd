@echo off
rem Registers Diya to start at this user's Windows logon and keep Sentinel
rem watching in the background. Runs with normal (non-admin) rights.
setlocal
cd /d "%~dp0.."

if not exist ".env" (
    echo .env was not found. Run scripts\setup_admin.py first, then run this file again.
    exit /b 1
)
where uv >nul 2>&1
if errorlevel 1 (
    echo uv was not found on PATH. Install uv, then run this file again.
    exit /b 1
)

findstr /I /C:"BRAIN_SENTINEL_ENABLED=on" .env >nul 2>&1
if errorlevel 1 (
    echo Note: BRAIN_SENTINEL_ENABLED is not "on" in .env.
    echo The API will still start at logon, but Sentinel scans stay off until you
    echo set BRAIN_SENTINEL_ENABLED=on and restart the API or sign out and back in.
)

schtasks /Create /TN "Diya background" /TR "\"%CD%\scripts\diya_background.cmd\"" /SC ONLOGON /RL LIMITED /F
if errorlevel 1 (
    echo Could not create the "Diya background" task. Check the message above.
    exit /b 1
)

echo.
echo Installed the "Diya background" task for this user at logon.
echo It runs scripts\diya_background.cmd with normal user rights and writes
echo logs to data\logs\diya-background.log.
echo Start it now with:        schtasks /Run /TN "Diya background"
echo Remove it with:           scripts\uninstall_diya_autostart.cmd
echo Logon-event monitoring (4624/4625/1102) still needs an elevated Diya;
echo the background task does not request administrator rights.
endlocal
