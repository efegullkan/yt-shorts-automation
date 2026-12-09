@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
title Dashboard - YT Shorts Automation

set "PY="
where py >nul 2>nul && set "PY=py"
if not defined PY ( where python >nul 2>nul && set "PY=python" )
if not defined PY ( echo Python was not found. Run setup.bat first. & pause & exit /b 1 )
if not exist .env ( echo .env is missing. Run setup.bat first. & pause & exit /b 1 )

echo Starting the render worker in a separate window...
start "Render worker - YT Shorts Automation" cmd /k "chcp 65001 >nul && %PY% manage.py worker"
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8000"
%PY% manage.py panel
pause
