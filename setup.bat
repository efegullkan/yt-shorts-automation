@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
title Setup - YT Shorts Automation

set "PY="
where py >nul 2>nul && set "PY=py"
if not defined PY ( where python >nul 2>nul && set "PY=python" )
if not defined PY (
  echo Python was not found. Install it with:  winget install Python.Python.3.12
  pause & exit /b 1
)

echo [1/5] Installing Python packages...
%PY% -m pip install --disable-pip-version-check -q -r requirements.txt || ( echo Package installation failed. & pause & exit /b 1 )

echo [2/5] Installing headless Chromium...
%PY% -m playwright install chromium || ( echo Chromium could not be downloaded. & pause & exit /b 1 )

echo [3/5] Checking FFmpeg...
where ffmpeg >nul 2>nul || (
  echo FFmpeg is missing, installing it...
  winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements
  echo FFmpeg installed. Close this window and run setup.bat AGAIN.
  pause & exit /b 1
)

echo [4/5] Settings file...
if not exist .env (
  copy .env.example .env >nul
  echo .env created. Notepad will open: set DB_PASSWORD ^(or DATABASE_KIND=sqlite^) and your API keys,
  echo save and close it, then press a key in this window.
  notepad .env
  pause
)

echo [5/5] Setting up the database...
%PY% manage.py setup-db || ( echo Database setup failed. Check the settings in .env. & pause & exit /b 1 )

echo.
%PY% manage.py check
echo.
echo Setup finished. Double-click start.bat to run.
pause
