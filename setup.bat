@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Build + installer in one go: tools\build.py already does both by default.
set PY=python
where py >nul 2>nul && set PY=py -3

%PY% tools\build.py
if errorlevel 1 (
  echo.
  echo Build failed. See the errors above.
  echo If only Inno Setup is missing, run build-exe.bat --no-installer instead.
  pause
  exit /b 1
)
pause
exit /b 0
