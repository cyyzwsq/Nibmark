# -*- coding: utf-8 -*-
"""Nibmark 唯一构建入口：清理 → PyInstaller → 瘦身 → 随附许可 → 可选安装包。

用法（在项目根目录）：
    python tools/build.py                # 出 dist/Nibmark 和安装包（若装了 Inno Setup）
    python tools/build.py --no-installer # 只出 dist/Nibmark
    python tools/build.py --keep-build   # 不清 build/ 与 dist/（增量打包，调试用）

`打包exe.bat` 与 `setup.bat` 都是这个脚本的薄封装，避免两份命令各写一遍、
打出来的包不一样。
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "Nibmark.spec"
DIST = ROOT / "dist"
APP_DIR = DIST / "Nibmark"
# 调试资源，发布包里用不到，删掉能省 ~83 MB
DEVTOOLS = (
    "qtwebengine_devtools_resources.pak",
    "qtwebengine_devtools_resources.debug.pak",
)
NOTICES = ("LICENSE", "THIRD_PARTY_NOTICES.md")


def log(message):
    print(f"[build] {message}", flush=True)


def run(cmd, **kwargs):
    log(" ".join(str(c) for c in cmd))
    subprocess.run([str(c) for c in cmd], cwd=ROOT, check=True, **kwargs)


def clean():
    for folder in (ROOT / "build", DIST):
        if folder.exists():
            log(f"清理 {folder.name}/")
            shutil.rmtree(folder, ignore_errors=True)


def make_exe():
    if not SPEC.is_file():
        raise SystemExit("缺少 Nibmark.spec：打包配置应当入库，不要依赖自动生成。")
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", str(SPEC)])


def prune():
    removed = 0
    for pak in DEVTOOLS:
        for path in DIST.rglob(pak):
            path.unlink(missing_ok=True)
            removed += 1
    log(f"删除调试资源 {removed} 个")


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
    args = parser.parse_args(argv)

    if not args.keep_build:
        clean()
    make_exe()
    prune()
    ship_notices()
    if not args.no_installer:
        make_installer()
    log(f"完成：{APP_DIR / 'Nibmark.exe'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
