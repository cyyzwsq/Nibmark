@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py -3
%PY% main.py
if errorlevel 1 (
  echo.
  echo 启动失败。请先安装依赖：
  echo     pip install -r requirements.txt
  echo 或双击 打包exe.bat 生成独立 exe。
  pause
)
