@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Run Nibmark from source. Needs: pip install -r requirements.txt
set PY=python
where py >nul 2>nul && set PY=py -3
%PY% main.py
if errorlevel 1 (
  echo.
  echo Failed to start. Install dependencies first:
  echo     pip install -r requirements.txt
  echo Or build a standalone exe with build-exe.bat.
  pause
)
