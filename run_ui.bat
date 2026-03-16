@echo off
setlocal

echo.
echo  ============================================================
echo   SDLC Nova Bedrock Framework v2 - Amazon Nova AI
echo   All stages powered by Amazon Bedrock Nova Pro/Lite
echo  ============================================================
echo.

:: ── Step 1: Free port 8080 reliably ──────────────────────────
echo [1/3] Freeing port 8080...
set "PORT=8080"
set "FOUND_PID="

for /f "tokens=5" %%P in ('netstat -ano 2^>nul ^| findstr /R ":%PORT% .*LISTENING"') do (
    set "FOUND_PID=%%P"
)

if defined FOUND_PID (
    echo       Found process on port %PORT% - PID: %FOUND_PID%
    powershell -Command "Stop-Process -Id %FOUND_PID% -Force -ErrorAction SilentlyContinue"
    echo       Stopped PID %FOUND_PID%

    :: Wait for OS to release the socket (TIME_WAIT state)
    echo       Waiting for port to be released...
    ping -n 4 127.0.0.1 >nul

    :: Double-check and force-kill if still present
    for /f "tokens=5" %%P in ('netstat -ano 2^>nul ^| findstr /R ":%PORT% .*LISTENING"') do (
        powershell -Command "Stop-Process -Id %%P -Force -ErrorAction SilentlyContinue"
        echo       Force-stopped PID %%P
    )
    ping -n 3 127.0.0.1 >nul
) else (
    echo       Port %PORT% is free.
)

:: ── Step 2: Install / update dependencies ────────────────────
echo.
echo [2/3] Installing / verifying Python dependencies...
pip install -r requirements.txt -q
if %errorlevel% neq 0 (
    echo  [WARN] pip install encountered an issue. Continuing anyway...
)

:: ── Step 3: Launch ────────────────────────────────────────────
echo.
echo [3/3] Starting SDLC Nova Bedrock Framework...
echo.
echo  ============================================================
echo   Open your browser at:  http://localhost:8080
echo   Amazon Bedrock:         Auto-detected on startup
echo   Press CTRL+C to stop
echo  ============================================================
echo.

python ui_app.py

pause
endlocal
