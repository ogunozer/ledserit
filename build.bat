@echo off
setlocal
cd /d "%~dp0"

echo =======================================================
echo   LED Panel Controller - Tek Dosya EXE Derleme (Build)
echo =======================================================

if not exist ".venv\Scripts\python.exe" (
    echo .venv bulunamadi! Once setup.bat calistirin.
    pause
    exit /b 1
)

echo [1/2] Uygulama ikonu hazirlaniyor...
".venv\Scripts\python.exe" scripts\generate_icon.py

echo [2/2] PyInstaller ile tek dosyalik EXE uretiliyor...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean LEDPanelController.spec
if errorlevel 1 (
    echo HATA: EXE derleme basarisiz oldu!
    pause
    exit /b 1
)

echo.
echo BASARILI! Calistirilabilir dosya:
echo   %cd%\dist\LEDPanelController.exe
echo.
pause
