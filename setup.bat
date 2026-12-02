@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ========================================================
echo   J.A.R.V.I.S. MARK V (v0.1.0-beta) - Hizli Kurulum
echo ========================================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [HATA] Python bulunamadi. Lutfen Python 3.10+ kurun: https://www.python.org/downloads/
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Sanal ortam ^(.venv^) olusturuluyor...
    python -m venv .venv
    if errorlevel 1 (
        echo [HATA] Sanal ortam olusturulamadi.
        pause
        exit /b 1
    )
) else (
    echo [1/4] Mevcut .venv bulundu, kullaniliyor...
)

echo [2/4] Paketler kuruluyor ^(bu islem ilk seferde birkac dakika surebilir^)...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [UYARI] Bazi paketler kurulamadi. Hata satirlarini kontrol edin.
)

if not exist ".env" (
    echo [3/4] .env dosyasi .env.example sablonundan olusturuluyor...
    copy /Y ".env.example" ".env" >nul
) else (
    echo [3/4] Mevcut .env korundu.
)

echo [4/4] Tasinabilir Jarvis.exe baslaticisi derleniyor...
".venv\Scripts\python.exe" tools\build_exe.py

echo.
echo ========================================================
echo   Kurulum Tamamlandi!
echo   1) .env dosyasina GEMINI_API_KEY girin ^(veya acilista Ayarlar'dan ekleyin^)
echo   2) Baslatmak icin Jarvis.exe veya run.bat dosyasina cift tiklayin.
echo ========================================================
pause
