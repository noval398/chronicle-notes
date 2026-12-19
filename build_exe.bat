@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "APP_NAME=ChronicleNotes"
set "ENTRY=chronicle_notes.py"
set "ICON=app_icon.ico"

REM Samakan nama file ikon (App_icon.ico -> app_icon.ico) supaya sama dengan nama di kode
if not exist "%~dp0%ICON%" (
    if exist "%~dp0App_icon.ico" copy /y "%~dp0App_icon.ico" "%~dp0%ICON%" >nul
)

set "PY=python"
where python >nul 2>nul
if errorlevel 1 set "PY=py"

%PY% --version >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python tidak ditemukan. Pasang dulu dari python.org.
    pause
    exit /b 1
)

%PY% -m PyInstaller --version >nul 2>nul
if errorlevel 1 (
    echo [INFO] Memasang PyInstaller...
    %PY% -m pip install --upgrade pip pyinstaller
    if errorlevel 1 (
        echo [ERROR] Gagal memasang PyInstaller.
        pause
        exit /b 1
    )
)

if exist "%~dp0build" rmdir /s /q "%~dp0build"
if exist "%~dp0dist" rmdir /s /q "%~dp0dist"
if exist "%~dp0%APP_NAME%.spec" del /q "%~dp0%APP_NAME%.spec"

if exist "%~dp0%ICON%" (
    echo [INFO] Build dengan ikon: %~dp0%ICON%
    %PY% -m PyInstaller --clean --noconfirm --noconsole --onefile --name "%APP_NAME%" --icon "%~dp0%ICON%" --add-data "%~dp0%ICON%;." "%~dp0%ENTRY%"
) else (
    echo [WARN] File ikon tidak ditemukan, build tanpa ikon.
    %PY% -m PyInstaller --clean --noconfirm --noconsole --onefile --name "%APP_NAME%" "%~dp0%ENTRY%"
)

if errorlevel 1 (
    echo [ERROR] Build gagal.
    pause
    exit /b 1
)

set "EXE_PATH=%~dp0dist\%APP_NAME%.exe"

REM Opsional: tanam ulang ikon ke EXE jika rcedit tersedia di PATH
if exist "%EXE_PATH%" if exist "%~dp0%ICON%" (
    where rcedit >nul 2>nul
    if not errorlevel 1 (
        echo [INFO] Menyuntikkan ulang ikon ke EXE dengan rcedit...
        rcedit "%EXE_PATH%" --set-icon "%~dp0%ICON%"
    )
)

REM Bersihkan cache ikon Explorer tanpa mematikan Explorer
echo [INFO] Menyegarkan cache ikon Windows...
ie4uinit.exe -ClearIconCache >nul 2>nul
ie4uinit.exe -show >nul 2>nul
%PY% -c "import ctypes; ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)" >nul 2>nul

echo.
echo [DONE] Hasil build: %EXE_PATH%
echo Jika ikon di File Explorer masih lama: tutup jendela folder, buka lagi, tekan F5.
pause
