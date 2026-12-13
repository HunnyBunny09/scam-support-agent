@echo off
setlocal
title SelamatPay simulator - start
cd /d "%~dp0"
set "URL=http://localhost:8100"

echo Checking Docker...
docker compose version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Docker was not found. Install Docker Desktop, then run this file again.
    goto :fail
)
docker ps >nul 2>&1
if errorlevel 1 (
    echo ERROR: Docker is not running. Start Docker Desktop, wait for "Engine running",
    echo then run this file again.
    goto :fail
)
if not exist ".env" copy /y ".env.example" ".env" >nul
powershell -NoProfile -Command "$p = (Resolve-Path '.env').Path; $t = [IO.File]::ReadAllText($p); $new = [regex]::Replace($t, '(?m)^SIM_TOKEN=[ \t]*(?=\r?$)', ('SIM_TOKEN=' + [guid]::NewGuid().ToString('N'))); if ($new -ne $t) { [IO.File]::WriteAllText($p, $new) }"
if errorlevel 1 (
    echo ERROR: Could not prepare the .env file.
    goto :fail
)
if exist "selamatpay-sim-image.tar" (
    docker load -i selamatpay-sim-image.tar
) else (
    docker image inspect selamatpay-sim-student:1.0 >nul 2>&1
)
if errorlevel 1 (
    echo ERROR: "selamatpay-sim-image.tar" is missing from this folder. Download the student package again.
    goto :fail
)
echo Starting the simulator...
docker compose up -d --force-recreate
if errorlevel 1 (
    echo ERROR: The simulator could not be started. Check that port 8100 is free.
    goto :fail
)
set /a tries=0
:wait_web
curl.exe -s -f -o nul --max-time 3 http://127.0.0.1:8100/health
if not errorlevel 1 goto :web_ready
set /a tries+=1
if %tries% gtr 40 (
    docker compose logs --tail 30 sim
    echo ERROR: The simulator did not respond in time.
    goto :fail
)
ping -n 3 127.0.0.1 >nul
goto :wait_web

:web_ready
if not defined NO_BROWSER start "" "%URL%/cases"
echo.
echo The simulator is running at %URL%
echo Start with the Case monitor: %URL%/cases    Connect your agent: %URL%/setup
echo To stop it, open a terminal in this folder and run:  docker compose down
echo.
pause
exit /b 0

:fail
echo.
pause
exit /b 1
