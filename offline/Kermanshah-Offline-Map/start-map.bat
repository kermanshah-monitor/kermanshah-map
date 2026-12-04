@echo off
cd /d "%~dp0"

echo Starting Kermanshah Offline Map...
echo.

if not exist "python\python.exe" (
    echo Portable Python was not found.
    pause
    exit /b 1
)

python\python.exe server.py

echo.
echo Map server stopped.
pause
