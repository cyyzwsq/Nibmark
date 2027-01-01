# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""Nibmark 唯一构建入口：清理 → PyInstaller → 瘦身 → 随附许可 → 可选安装包。

用法（在项目根目录）：
    python tools/build.py                # 出 dist/Nibmark 和安装包（若装了 Inno Setup）
    python tools/build.py --no-installer # 只出 dist/Nibmark
    python tools/build.py --keep-build   # 不清 build/ 与 dist/（增量打包，调试用）
    python tools/build.py --full         # 不裁剪 Qt 运行时（排查缺 DLL 时用）
    python tools/build.py --no-sw-opengl # 连软件 OpenGL 兜底一起删，再省 19 MB

`build-exe.bat` 与 `setup.bat` 都是这个脚本的薄封装，避免两份命令各写一遍、
打出来的包不一样。
"""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "Nibmark.spec"
DIST = ROOT / "dist"
APP_DIR = DIST / "Nibmark"
BUILD_DIR = ROOT / "build"
VERSION_FILE = BUILD_DIR / "version_info.txt"
# 调试资源，发布包里用不到，删掉能省 ~83 MB
DEVTOOLS = (
    "qtwebengine_devtools_resources.pak",
    "qtwebengine_devtools_resources.debug.pak",
)
NOTICES = ("LICENSE", "THIRD_PARTY_NOTICES.md")

# PyQt6 的 PyInstaller hook 会把整个 Qt 装进来，但本程序只用 Core / Gui /
# Network / Widgets / WebEngineCore / WebEngineWidgets：预览是 WebEngine 渲染
# HTML，用不到 QtQuick3D、QML 控件样式、多媒体这些运行时。下面三张表就是
# 「确实不会被加载」的部分，删完省 ~90 MB 体积和 2000+ 个文件。
KEEP_LOCALES = ("en-US.pak", "zh-CN.pak")
KEEP_TRANSLATIONS = {
    "qtbase_zh_CN.qm", "qtbase_en.qm",
    "qtwebengine_zh_CN.qm", "qtwebengine_en-US.qm",
}
UNUSED_QT_DLLS = (
    "Qt6Quick3D*.dll", "Qt6ShaderTools.dll", "Qt6QuickControls2*.dll",
    "Qt6QuickTemplates2.dll", "Qt6QuickDialogs2QuickImpl.dll",
    "Qt6QuickNativeStyle.dll", "Qt6QuickParticles.dll", "Qt6QuickEffects.dll",
    "Qt6Multimedia.dll", "Qt6SpatialAudio.dll", "Qt6RemoteObjects.dll",
    "Qt6WebEngineQuick.dll",
)
UNUSED_QML_DIRS = (
    "QtQuick3D", "QtMultimedia", "QtRemoteObjects", "QtSensors",
    "QtTest", "QtTextToSpeech", "QtWebSockets",
)
# 软件 OpenGL 兜底（19.7 MB）：远程桌面、老显卡上没它可能画不出窗口，
# 默认保留，加 --no-sw-opengl 才删。
SW_OPENGL = "opengl32sw.dll"


def log(message):
    print(f"[build] {message}", flush=True)


def run(cmd, **kwargs):
    log(" ".join(str(c) for c in cmd))
    subprocess.run([str(c) for c in cmd], cwd=ROOT, check=True, **kwargs)


def app_version():
    """版本号只认一个源头：nibmark/config.py 的 __version__。"""
    sys.path.insert(0, str(ROOT))
    from nibmark.config import __version__  # noqa: E402
    return __version__


def setup_version():
    """安装包文件名与「应用和功能」里的版本来自 setup.iss 的 AppVer。"""
    iss = ROOT / "setup.iss"
    if not iss.is_file():
        return ""
    found = re.search(r'#define\s+AppVer\s+"([^"]+)"',
                      iss.read_text(encoding="utf-8", errors="replace"))
    return found.group(1) if found else ""


def check_versions(version):
    stated = setup_version()
    if stated != version:
        raise SystemExit(
            f"版本号不一致：nibmark/config.py = {version}，setup.iss AppVer = "
            f"{stated or '（缺失）'}；两边改一致再打包，否则包名和程序内版本会对不上。")
    log(f"版本号一致：{version}")


def write_version_file(version):
    """给 Nibmark.exe 写 Windows 文件属性（文件版本 / 产品版本 / 描述）。

    以前 exe 上这些字段是空的，资源管理器里看属性全是「-」，
    也看不出装的是哪个版本；这里按 config 的版本号生成后交给 spec。
    """
    parts = [int(x) for x in (version.split(".") + ["0", "0", "0"])[:4]]
    tuple4 = ", ".join(str(p) for p in parts)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    VERSION_FILE.write_text(
        "VSVersionInfo(\n"
        "  ffi=FixedFileInfo(\n"
        f"    filevers=({tuple4}),\n"
        f"    prodvers=({tuple4}),\n"
        "    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0,\n"
        "    date=(0, 0)\n"
        "  ),\n"
        "  kids=[\n"
        "    StringFileInfo([\n"
        "      StringTable(\n"
        "        '080404B0',\n"
        "        [StringStruct('CompanyName', 'Nibmark'),\n"
        "         StringStruct('FileDescription', 'Nibmark — 本地 Markdown 编辑器'),\n"
        f"         StringStruct('FileVersion', '{version}'),\n"
        "         StringStruct('InternalName', 'Nibmark'),\n"
        "         StringStruct('LegalCopyright', 'GPL-3.0-or-later'),\n"
        "         StringStruct('OriginalFilename', 'Nibmark.exe'),\n"
        "         StringStruct('ProductName', 'Nibmark'),\n"
        f"         StringStruct('ProductVersion', '{version}')])\n"
        "    ]),\n"
        "    VarFileInfo([VarStruct('Translation', [2052, 1200])])\n"
        "  ]\n"
        ")\n",
        encoding="utf-8")
    log(f"写入版本资源 {version} → {VERSION_FILE.relative_to(ROOT)}")


def clean():
    for folder in (ROOT / "build", DIST):
        if folder.exists():
            log(f"清理 {folder.name}/")
            shutil.rmtree(folder, ignore_errors=True)


def make_exe():
    if not SPEC.is_file():
        raise SystemExit("缺少 Nibmark.spec：打包配置应当入库，不要依赖自动生成。")
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", str(SPEC)])


def _delete(paths):
    """删掉一批文件 / 目录，返回释放的字节数。"""
    freed = 0
    for path in paths:
        if path.is_dir():
            freed += sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
            shutil.rmtree(path, ignore_errors=True)
        elif path.is_file():
            freed += path.stat().st_size
            path.unlink(missing_ok=True)
    return freed


def prune(slim=True, keep_sw_opengl=True, dist=None):
    """删掉发布包里用不到的东西；返回释放的字节数，便于测试与日志核对。"""
    dist = Path(dist) if dist else DIST
    removed = 0
    for pak in DEVTOOLS:
        for path in dist.rglob(pak):
            path.unlink(missing_ok=True)
            removed += 1
    log(f"删除调试资源 {removed} 个")
    if not slim:
        log("按 --full 要求保留完整 Qt 运行时")
        return 0

    qt = dist / "Nibmark" / "_internal" / "PyQt6" / "Qt6"
    freed = 0

    if (qt / "translations" / "qtwebengine_locales").is_dir():
        freed += _delete(p for p in (qt / "translations" / "qtwebengine_locales").glob("*.pak")
                         if p.name not in KEEP_LOCALES)
    if (qt / "translations").is_dir():
        freed += _delete(p for p in (qt / "translations").glob("*.qm")
                         if p.name not in KEEP_TRANSLATIONS)

    bins = []
    for pattern in UNUSED_QT_DLLS:
        bins.extend(qt.joinpath("bin").glob(pattern))
    freed += _delete(bins)

    if (qt / "qml").is_dir():
        freed += _delete(qt / "qml" / name for name in UNUSED_QML_DIRS
                         if (qt / "qml" / name).exists())

    if not keep_sw_opengl:
        freed += _delete([qt / "bin" / SW_OPENGL])

    log(f"瘦身：释放 {freed / 1024 / 1024:.1f} MB（Qt 运行时按实际用到的模块裁剪）")
    return freed


def ship_notices():
    if not APP_DIR.is_dir():
        return
    for name in NOTICES:
        src = ROOT / name
        if src.is_file():
            shutil.copy2(src, APP_DIR / name)
    log("随包附上 LICENSE 与 THIRD_PARTY_NOTICES.md")


def find_iscc():
    candidates = [
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
        Path.home() / "AppData/Local/Programs/Inno Setup 6/ISCC.exe",
    ]
    for path in candidates:
        if path.is_file():
            return path
    found = shutil.which("ISCC")
    return Path(found) if found else None


def make_installer():
    iscc = find_iscc()
    if not iscc:
        log("未找到 Inno Setup 6，跳过安装包（只保留 dist/Nibmark）")
        return False
    run([iscc, str(ROOT / "setup.iss")])
    log("安装包已生成到 installer/")
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description="Nibmark 构建脚本")
    parser.add_argument("--no-installer", action="store_true", help="只打包 exe 目录")
    parser.add_argument("--keep-build", action="store_true", help="不清理旧产物")
    parser.add_argument("--full", action="store_true",
                        help="保留完整 Qt 运行时（排查缺 DLL 时用）")
    parser.add_argument("--no-sw-opengl", action="store_true",
                        help="连带删掉软件 OpenGL 兜底 opengl32sw.dll，再省 19 MB")
    args = parser.parse_args(argv)

    if not args.keep_build:
        clean()
    version = app_version()
    check_versions(version)
    write_version_file(version)
    make_exe()
    prune(slim=not args.full, keep_sw_opengl=not args.no_sw_opengl)
    ship_notices()
    if not args.no_installer:
        make_installer()
    log(f"完成：{APP_DIR / 'Nibmark.exe'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
