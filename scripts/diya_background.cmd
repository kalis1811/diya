@echo off
rem Runs the Diya API (and Sentinel scans when enabled) for the logon task.
rem Started by the "Diya background" scheduled task; safe to run by hand.
setlocal
cd /d "%~dp0.."

set "BRAIN_API_HOST=127.0.0.1"
set "PYTHONUNBUFFERED=1"
set "LOG_DIR=%CD%\data\logs"
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

where uv >nul 2>&1
if errorlevel 1 (
    echo uv was not found on PATH. Diya background start aborted.
    echo Install uv, then run scripts\install_diya_autostart.cmd again.
    exit /b 1
)

echo [%DATE% %TIME%] Starting Diya API for background monitoring.>> "%LOG_DIR%\diya-background.log"

for /f "delims=" %%U in ('uv run python -c "from brain.config import get_settings; print(get_settings().mcp_public_url)" 2^>nul') do set "DIYA_MCP_PUBLIC_URL=%%U"
if not defined DIYA_MCP_PUBLIC_URL goto run_api
echo [%DATE% %TIME%] Starting Diya remote MCP server in the background.>> "%LOG_DIR%\diya-background.log"
start "Diya MCP (background)" /min cmd /c "uv run python -m brain.mcp_server --http >> "%LOG_DIR%\diya-mcp.log" 2>&1"

:run_api
uv run python scripts/watchdog_api.py >> "%LOG_DIR%\diya-background.log" 2>&1
set "EXIT_CODE=%ERRORLEVEL%"
echo [%DATE% %TIME%] Diya API exited with code %EXIT_CODE%.>> "%LOG_DIR%\diya-background.log"
exit /b %EXIT_CODE%
