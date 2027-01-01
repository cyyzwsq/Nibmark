# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""打包瘦身规则的行为测试：白名单内的文件留下，白名单外的删掉。

这些规则如果写错（比如把 `en-US.pak` 也删了、或把 `Qt6Core.dll` 卷进去），
装出来的程序要么界面乱码要么根本起不来，所以按表逐个断言。
"""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load_build():
    spec = importlib.util.spec_from_file_location("nibmark_build", ROOT / "tools" / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build = _load_build()


def _touch(path, size=1024):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


@pytest.fixture()
def dist(tmp_path):
    """造一份和 PyInstaller 产物同构的目录树。"""
    qt = tmp_path / "Nibmark" / "_internal" / "PyQt6" / "Qt6"
    locales = qt / "translations" / "qtwebengine_locales"
    for name in ("en-US.pak", "zh-CN.pak", "de.pak", "ja.pak"):
        _touch(locales / name)
    for name in ("qtbase_zh_CN.qm", "qtbase_de.qm", "qtwebengine_en-US.qm"):
        _touch(qt / "translations" / name)
    for name in ("Qt6Core.dll", "Qt6Quick3D.dll", "Qt6Quick3DHelpers.dll",
                 "Qt6ShaderTools.dll", "Qt6QuickControls2Material.dll",
                 "Qt6WebEngineCore.dll", "opengl32sw.dll"):
        _touch(qt / "bin" / name)
    for name in ("QtQuick", "QtQuick3D", "QtMultimedia", "QtWebEngine"):
        _touch(qt / "qml" / name / "qmldir")
    _touch(tmp_path / "Nibmark" / "_internal" / "PyQt6" / "Qt6" / "resources"
           / "qtwebengine_devtools_resources.pak")
    return tmp_path


def test_locales_only_keep_en_and_zh(dist):
    build.prune(dist=dist)
    kept = sorted(p.name for p in (dist / "Nibmark" / "_internal" / "PyQt6" / "Qt6"
                                   / "translations" / "qtwebengine_locales").iterdir())
    assert kept == ["en-US.pak", "zh-CN.pak"]


def test_translations_keep_base_zh_and_webengine(dist):
    build.prune(dist=dist)
    kept = sorted(p.name for p in (dist / "Nibmark" / "_internal" / "PyQt6" / "Qt6"
                                   / "translations").glob("*.qm"))
    assert kept == ["qtbase_zh_CN.qm", "qtwebengine_en-US.qm"]


def test_unused_qt_dlls_removed_but_core_kept(dist):
    build.prune(dist=dist)
    bin_dir = dist / "Nibmark" / "_internal" / "PyQt6" / "Qt6" / "bin"
    names = {p.name for p in bin_dir.iterdir()}
    assert "Qt6WebEngineCore.dll" in names
    assert "Qt6Core.dll" in names
    assert "opengl32sw.dll" in names          # 默认保留软件 OpenGL 兜底
    for gone in ("Qt6Quick3D.dll", "Qt6Quick3DHelpers.dll", "Qt6ShaderTools.dll",
                 "Qt6QuickControls2Material.dll"):
        assert gone not in names


def test_unused_qml_dirs_removed_but_quick_kept(dist):
    build.prune(dist=dist)
    qml = dist / "Nibmark" / "_internal" / "PyQt6" / "Qt6" / "qml"
    assert {p.name for p in qml.iterdir()} == {"QtQuick", "QtWebEngine"}


def test_devtools_resources_removed(dist):
    build.prune(dist=dist)
    assert not list(dist.rglob("qtwebengine_devtools_resources*.pak"))


def test_devtools_and_slim_report_freed_bytes(dist):
    freed = build.prune(dist=dist)
    assert freed > 0


def test_full_keeps_everything_but_devtools(dist):
    build.prune(dist=dist, slim=False)
    qt = dist / "Nibmark" / "_internal" / "PyQt6" / "Qt6"
    assert (qt / "bin" / "Qt6Quick3D.dll").is_file()
    assert len(list((qt / "translations" / "qtwebengine_locales").glob("*.pak"))) == 4
    assert not list(dist.rglob("qtwebengine_devtools_resources*.pak"))


def test_no_sw_opengl_drops_fallback(dist):
    build.prune(dist=dist, keep_sw_opengl=False)
    assert not (dist / "Nibmark" / "_internal" / "PyQt6" / "Qt6" / "bin"
                / "opengl32sw.dll").exists()


def test_prune_is_idempotent(dist):
    build.prune(dist=dist)
    assert build.prune(dist=dist) == 0


def test_build_module_exposes_cli_flags():
    """--full / --no-sw-opengl 是给用户排查问题用的开关，别悄悄丢掉。"""
    parser_help = (ROOT / "tools" / "build.py").read_text(encoding="utf-8")
    assert "--full" in parser_help
    assert "--no-sw-opengl" in parser_help
