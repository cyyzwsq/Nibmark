# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置。

版本资源（文件属性里的「文件版本 / 产品版本」）由 tools/build.py 在打包前
按 nibmark/config.py 的 __version__ 生成到 build/version_info.txt，这里存在就用。
"""
import os
from pathlib import Path

ROOT = Path(os.path.abspath(SPECPATH))     # SPECPATH 本身就是 spec 所在目录
_VER_FILE = ROOT / "build" / "version_info.txt"


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[('libs', 'libs'), ('themes', 'themes'), ('app.ico', '.'),
           ('LICENSE', '.'), ('THIRD_PARTY_NOTICES.md', '.')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'PIL', 'numpy'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Nibmark',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['app.ico'],
    version=str(_VER_FILE) if _VER_FILE.is_file() else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Nibmark',
)
