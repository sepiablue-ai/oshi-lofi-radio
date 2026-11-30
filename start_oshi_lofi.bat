@echo off
setlocal
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"

rem Per-PC settings (ComfyUI folder etc.). Copy local_settings.example.bat to local_settings.bat.
if exist "%~dp0local_settings.bat" call "%~dp0local_settings.bat"

if not exist "%~dp0.venv\Scripts\python.exe" (
    echo [ERROR] Python venv not found: %~dp0.venv\Scripts\python.exe
    pause
    exit /b 1
)

echo ========================================================
echo   Oshi Lo-Fi Radio Launcher (GPU 0 / ComfyUI + App)
echo ========================================================
"%~dp0.venv\Scripts\python.exe" -X utf8 -m backend.launcher %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [launcher] exited with code %EXIT_CODE%
    pause
)
endlocal & exit /b %EXIT_CODE%
