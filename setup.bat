py -3 -m PyInstaller --noconfirm --windowed --name Nibmark ^
  --icon app.ico --exclude-module tkinter --exclude-module PIL ^
  --add-data "libs;libs" --add-data "themes;themes" --add-data "app.ico;." main.py

rem 删掉 DevTools 调试资源，省 84 MB
del /q dist\Nibmark\_internal\PyQt6\Qt6\resources\qtwebengine_devtools_*

set "ISCC="
where ISCC.exe >nul 2>nul && for /f "delims=" %%I in ('where ISCC.exe') do set "ISCC=%%I"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC (
  echo 未找到 Inno Setup 6，请安装后重试。
  exit /b 1
)
"%ISCC%" setup.iss