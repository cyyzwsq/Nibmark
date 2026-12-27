@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py -3

echo [1/4] 安装打包工具 ...
%PY% -m pip install --upgrade pyinstaller >nul
if errorlevel 1 goto :fail

echo [2/4] 清理旧产物 ...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist Nibmark.spec del /q Nibmark.spec

echo [3/4] 开始打包 ...
%PY% -m PyInstaller --noconfirm --windowed --name Nibmark ^
  --icon app.ico ^
  --exclude-module tkinter --exclude-module PIL --exclude-module numpy ^
  --add-data "libs;libs" --add-data "themes;themes" --add-data "app.ico;." main.py
if errorlevel 1 goto :fail

echo [4/4] 删掉用不到的调试资源（省 83 MB）...
if exist "dist\Nibmark\_internal\PyQt6\Qt6\resources\qtwebengine_devtools_resources.debug.pak" ^
  del /q "dist\Nibmark\_internal\PyQt6\Qt6\resources\qtwebengine_devtools_resources.debug.pak"
if exist "dist\Nibmark\_internal\PyQt6\Qt6\resources\qtwebengine_devtools_resources.pak" ^
  del /q "dist\Nibmark\_internal\PyQt6\Qt6\resources\qtwebengine_devtools_resources.pak"

echo.
echo 打包完成：dist\Nibmark\Nibmark.exe
echo 分发时请把整个 dist\Nibmark 文件夹一起发出去。
echo 想做安装包：用 Inno Setup 编译 setup.iss
pause
exit /b 0

:fail
echo.
echo 打包失败，请查看上方错误信息。
pause
exit /b 1
