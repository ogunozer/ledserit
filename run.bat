@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo .venv bulunamadi! Once setup.bat dosyasini calistirin.
    pause
    exit /b 1
)

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "main.py" %*
) else (
    ".venv\Scripts\python.exe" "main.py" %*
)
