@echo off
setlocal
cd /d "%~dp0"

where uv >nul 2>&1
if errorlevel 1 (
    echo Could not find uv. Install uv first, then run this file again.
    pause
    exit /b 1
)

set "FLUTTER_CMD="
if defined FLUTTER_ROOT if exist "%FLUTTER_ROOT%\bin\flutter.bat" set "FLUTTER_CMD=%FLUTTER_ROOT%\bin\flutter.bat"
if not defined FLUTTER_CMD if exist "C:\flutter_windows_3.38.7-stable\flutter\bin\flutter.bat" set "FLUTTER_CMD=C:\flutter_windows_3.38.7-stable\flutter\bin\flutter.bat"
if not defined FLUTTER_CMD (
    where flutter >nul 2>&1
    if not errorlevel 1 set "FLUTTER_CMD=flutter"
)
if not defined FLUTTER_CMD (
    echo Could not find Flutter. Set FLUTTER_ROOT or add Flutter to PATH, then run this file again.
    pause
    exit /b 1
)

choice /C YN /M "Allow your phone to connect to Diya on this private Wi-Fi network"
if errorlevel 2 goto phone_access_off
set "DIYA_PHONE_ACCESS=Y"
set "BRAIN_API_HOST=0.0.0.0"
goto phone_access_set

:phone_access_off
set "DIYA_PHONE_ACCESS=N"
set "BRAIN_API_HOST=127.0.0.1"

:phone_access_set
echo Building the Diya Flutter app...
pushd "%~dp0flutter_frontend"
call "%FLUTTER_CMD%" build windows --release
if errorlevel 1 (
    popd
    echo Flutter build failed. Check the message above and try again.
    pause
    exit /b 1
)
popd

echo Checking for an existing Diya API...
powershell -NoProfile -ExecutionPolicy Bypass -Command "try {$r=Invoke-RestMethod -Uri 'http://127.0.0.1:8400/health' -TimeoutSec 3; if(($r.status -eq 'ok' -or $r.status -eq 'needs_ingest') -and $r.model){Write-Host ('Diya API is already running. Voice input: {0}; voice output: {1}.' -f $r.voice.stt,$r.voice.tts); exit 0}}catch{}; exit 1"
if not errorlevel 1 goto api_is_running

powershell -NoProfile -ExecutionPolicy Bypass -Command "if (Test-NetConnection 127.0.0.1 -Port 8400 -InformationLevel Quiet) { exit 0 } else { exit 1 }"
if errorlevel 1 goto port_is_free
echo Port 8400 is in use, but the service is not responding as Diya.
echo Stop the other process using port 8400, then run this file again.
pause
exit /b 1

:api_is_running
echo The Diya API is already running on port 8400.
if /i "%DIYA_PHONE_ACCESS%"=="Y" goto restart_existing_api
choice /C YN /M "Restart the API to load the latest project code"
if errorlevel 2 goto launch_flutter
:restart_existing_api
set "DIYA_API_PID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":8400 .*LISTENING"') do set "DIYA_API_PID=%%P"
if not defined DIYA_API_PID (
    echo Could not identify the process listening on port 8400. The API was not stopped.
    pause
    exit /b 1
)
echo Stopping the existing Diya API process %DIYA_API_PID%...
taskkill /PID %DIYA_API_PID% /T /F >nul
if errorlevel 1 (
    echo Could not stop the existing API. Close its terminal window and run this file again.
    pause
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$free=$false; for($i=0;$i -lt 15;$i++){if(-not (Test-NetConnection 127.0.0.1 -Port 8400 -InformationLevel Quiet)){$free=$true; break}; Start-Sleep -Seconds 1}; if(-not $free){exit 1}"
if errorlevel 1 (
    echo Port 8400 did not become free. Check the existing API process before retrying.
    pause
    exit /b 1
)
goto port_is_free

:port_is_free
echo Preparing Diya's Python environment...
findstr /I /R /C:"^BRAIN_STT_ENGINE=faster-whisper$" .env >nul 2>&1
if not errorlevel 1 (
    echo Preserving the Faster-Whisper local speech runtime...
    uv sync --extra whisper
) else (
    uv sync
)
if errorlevel 1 (
    echo Dependency setup failed. Check the message above and try again.
    pause
    exit /b 1
)

echo Checking the local admin login...
uv run python -c "from brain.config import get_settings; import sys; sys.exit(0 if len(get_settings().admin_password) >= 10 else 1)"
if errorlevel 1 (
    echo First run: set up the private owner login.
    call uv run python scripts/setup_admin.py
    if errorlevel 1 (
        echo Admin setup did not complete.
        pause
        exit /b 1
    )
)

for /f "delims=" %%M in ('uv run python -c "from brain.config import get_settings; print(get_settings().llm_model)"') do set "DIYA_CHAT_MODEL=%%M"
for /f %%B in ('uv run python -c "from brain.config import get_settings; print(get_settings().embed_backend)"') do set "EMBED_BACKEND=%%B"
if /i "%EMBED_BACKEND%"=="sie" (
    echo Starting Superlinked SIE for document embeddings...
    where docker >nul 2>&1
    if errorlevel 1 (
        echo Docker was not found. Start Docker Desktop and try again.
        pause
        exit /b 1
    )
    docker compose --profile sie up -d sie
    if errorlevel 1 (
        echo Could not start the SIE embedding service.
        pause
        exit /b 1
    )
)

echo Checking configured chat and embedding models for "%DIYA_CHAT_MODEL%"...
call uv run python scripts/check_models.py
if errorlevel 1 (
    pause
    exit /b 1
)

echo Updating the local document index...
uv run python -m brain.ingest
if errorlevel 1 (
    echo Indexing failed. Check that the configured chat and embedding services are running.
    pause
    exit /b 1
)

where docker >nul 2>&1
if errorlevel 1 goto check_mongodb
echo Starting MongoDB with Docker...
docker compose up -d mongodb
if errorlevel 1 echo Docker could not start MongoDB. Checking for an existing MongoDB server...
if errorlevel 1 goto check_mongodb
goto mongodb_ready

:check_mongodb
powershell -NoProfile -ExecutionPolicy Bypass -Command "if (Test-NetConnection 127.0.0.1 -Port 27017 -InformationLevel Quiet) { exit 0 } else { exit 1 }"
if errorlevel 1 (
    echo MongoDB is not installed or running. Diya will open with local fallback storage.
    echo Conversations will not be saved to MongoDB until you install or start MongoDB.
) else (
    echo Using the MongoDB server already running on this computer.
)

:mongodb_ready
echo Starting Diya API in a new window...
start "Diya API" /D "%~dp0" cmd /k "set BRAIN_API_HOST=%BRAIN_API_HOST%&& uv run python scripts/watchdog_api.py"

echo Waiting for Diya to become ready...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ready=$false; for($i=0;$i -lt 60;$i++){try{$r=Invoke-RestMethod -Uri 'http://127.0.0.1:8400/health' -TimeoutSec 2; if($r){$ready=$true; break}}catch{}; Start-Sleep -Seconds 1}; if(-not $ready){exit 1}"
if errorlevel 1 (
    echo Diya did not respond within 60 seconds. Check the Diya API window for errors.
    pause
    exit /b 1
)

:launch_flutter
if /i "%DIYA_PHONE_ACCESS%"=="Y" (
    for /f "usebackq delims=" %%I in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\get_lan_ip.ps1"`) do set "DIYA_PHONE_IP=%%I"
    if defined DIYA_PHONE_IP echo On your phone, connect to http://%DIYA_PHONE_IP%:8400
    if not defined DIYA_PHONE_IP echo Could not detect your Wi-Fi address. Run ipconfig and use the IPv4 Address under Wireless LAN adapter Wi-Fi at http://YOUR-LAPTOP-IP:8400
)
set "FLUTTER_DIR=%~dp0flutter_frontend\build\windows\x64\runner\Release"
set "FLUTTER_APP=%FLUTTER_DIR%\flutter_frontend.exe"
if not exist "%FLUTTER_APP%" (
    echo Flutter app was not found at "%FLUTTER_APP%".
    echo Build the Windows app from the flutter_frontend folder, then run this file again.
    pause
    exit /b 1
)

echo Launching Diya Flutter app...
start "Diya" /D "%FLUTTER_DIR%" "%FLUTTER_APP%"
if errorlevel 1 (
    echo Could not launch the Diya Flutter app.
    pause
    exit /b 1
)

echo Diya desktop is open. The latest Flutter voice screen is included in this build.
echo Keep the Diya API window running while you use it.
if /i "%DIYA_PHONE_ACCESS%"=="Y" echo Keep your phone and laptop on the same private Wi-Fi network. Enter the address above in the Diya app's Server address field.
endlocal
