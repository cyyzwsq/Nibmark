@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 打包统一走 tools\build.py：清理 → PyInstaller → 瘦身 → 附许可 → 可选安装包
set PY=python
where py >nul 2>nul && set PY=py -3

%PY% tools\build.py %*
if errorlevel 1 (
  echo.
  echo 打包失败，请查看上方错误信息。
  pause
  exit /b 1
)
echo.
echo 产物：dist\Nibmark\Nibmark.exe（分发时连整个文件夹一起给）
pause
exit /b 0
