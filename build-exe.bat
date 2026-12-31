@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Thin wrapper around tools\build.py:
rem clean -> PyInstaller -> prune DevTools -> ship notices -> optional installer
set PY=python
where py >nul 2>nul && set PY=py -3

%PY% tools\build.py %*
if errorlevel 1 (
  echo.
  echo Build failed. See the errors above.
  pause
  exit /b 1
)
echo.
echo Output: dist\Nibmark\Nibmark.exe (ship the whole folder)
pause
exit /b 0
