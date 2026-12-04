@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion

cd /d "%~dp0"

set "VENV_DIR=%~dp0.venv"
set "VENV_PYTHON=%VENV_DIR%\Scripts\python.exe"
set "REQ_FILE=%~dp0requirements.txt"
set "STAMP_FILE=%VENV_DIR%\.deps_sha256"

echo ==================================================
echo   Gemini 3.8 TTS Studio - Launcher
echo ==================================================
echo.

REM --- 1. Python 3.11+ finden ---
set "SYS_PYTHON="
where py >nul 2>&1
if %errorlevel%==0 (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
    if %errorlevel%==0 set "SYS_PYTHON=py -3"
)

if not defined SYS_PYTHON (
    where python >nul 2>&1
    if %errorlevel%==0 (
        python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
        if %errorlevel%==0 set "SYS_PYTHON=python"
    )
)

if not defined SYS_PYTHON (
    echo [FEHLER] Python 3.11 oder neuer wurde nicht gefunden.
    echo Bitte installiere Python 3.11+ von https://www.python.org/downloads/
    echo und aktiviere beim Installieren "Add python.exe to PATH".
    echo.
    pause
    exit /b 1
)

REM --- 2. Virtuelle Umgebung (.venv) bei Bedarf anlegen ---
if not exist "%VENV_PYTHON%" (
    echo [INFO] Erstelle virtuelle Umgebung in .venv ...
    %SYS_PYTHON% -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo [FEHLER] Konnte .venv nicht erstellen.
        pause
        exit /b 1
    )
)

REM --- 3. Pakete aus requirements.txt installieren / aktualisieren ---
set "REQ_HASH="
for /f "usebackq delims=" %%H in (`"%VENV_PYTHON%" -c "import hashlib, pathlib; print(hashlib.sha256(pathlib.Path(r'%REQ_FILE%').read_bytes()).hexdigest())"`) do (
    set "REQ_HASH=%%H"
)

set "INSTALLED_HASH="
if exist "%STAMP_FILE%" (
    set /p INSTALLED_HASH=<"%STAMP_FILE%"
)

if not "!REQ_HASH!"=="!INSTALLED_HASH!" (
    echo [INFO] Installiere bzw. aktualisiere Abhaengigkeiten aus requirements.txt ...
    "%VENV_PYTHON%" -m pip install --upgrade pip
    if errorlevel 1 (
        echo [WARNUNG] pip-Upgrade fehlgeschlagen, fahre mit Installation fort...
    )
    "%VENV_PYTHON%" -m pip install -r "%REQ_FILE%"
    if errorlevel 1 (
        echo [FEHLER] Paketinstallation fehlgeschlagen.
        pause
        exit /b 1
    )
    > "%STAMP_FILE%" echo !REQ_HASH!
)

REM --- 4. App starten ---
echo [INFO] Starte Gemini 3.8 TTS Studio ...
"%VENV_PYTHON%" "%~dp0main.py"
if errorlevel 1 (
    echo.
    echo [FEHLER] Die Anwendung wurde mit einem Fehler beendet.
    pause
    exit /b 1
)

endlocal
