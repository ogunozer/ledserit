@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   LED Panel Controller - Kurulum (Setup)
echo ============================================

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Sanal ortam (.venv) olusturuluyor (Python 3.12)...
    py -3.12 -m venv .venv
    if errorlevel 1 (
        echo Python 3.12 bulunamadi, varsayilan Python deneniyor...
        python -m venv .venv
        if errorlevel 1 (
            echo HATA: Python bulunamadi!
            pause
            exit /b 1
        )
    )
) else (
    echo [1/3] Mevcut .venv bulundu.
)

echo [2/3] pip guncelleniyor...
".venv\Scripts\python.exe" -m pip install --upgrade pip

echo [3/3] Bagimliliklar kuruluyor...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo HATA: Bagimlilik kurulumu basarisiz oldu.
    pause
    exit /b 1
)

echo.
echo Kurulum basariyla tamamlandi! Baslatmak icin run.bat dosyasina tiklayin.
pause
