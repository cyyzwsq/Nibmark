@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 兼容旧习惯：setup.bat 就是"打包 + 安装包"，统一交给 tools\build.py
set PY=python
where py >nul 2>nul && set PY=py -3

%PY% tools\build.py
if errorlevel 1 (
  echo.
  echo 打包失败，请查看上方错误信息（若只是缺 Inno Setup，可先跑 打包exe.bat --no-installer）。
  pause
  exit /b 1
)
pause
exit /b 0
