# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""许可一致性：LICENSE、程序元数据、安装脚本、界面文案、源码头必须都指向 GPLv3。

改许可这种事最容易漏掉一处——比如 README 改了、exe 的版权字段还是旧值，
或者某个新加的模块忘了带 SPDX 头。这里把该一致的点逐条钉住。
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nibmark import config  # noqa: E402

SPDX = "SPDX-License-Identifier: GPL-3.0-or-later"


def _read(name):
    return (ROOT / name).read_text(encoding="utf-8-sig", errors="replace")


class LicenseFileTests(unittest.TestCase):
    def test_license_is_the_official_gplv3_text(self):
        text = _read("LICENSE")
        self.assertIn("GNU GENERAL PUBLIC LICENSE", text)
        self.assertIn("Version 3, 29 June 2007", text)
        self.assertIn("END OF TERMS AND CONDITIONS", text)
        # 官方全文约 35 KB，太小的多半是截断或被换成了标题
        self.assertGreater(len(text), 30000)

    def test_license_is_not_bsd_anymore(self):
        text = _read("LICENSE")
        self.assertNotIn("BSD 3-Clause License", text)
        self.assertNotIn("Redistribution and use in source and binary forms", text)


class MetadataTests(unittest.TestCase):
    def test_config_license_id(self):
        self.assertEqual(config.LICENSE_ID, "GPL-3.0-or-later")

    def test_source_urls_point_at_the_repos(self):
        self.assertIn("github.com", config.SOURCE_HOME)
        self.assertIn("gitee.com", config.SOURCE_MIRROR)

    def test_exe_copyright_field_is_gpl(self):
        self.assertIn("GPL-3.0-or-later", _read("tools/build.py"))
        self.assertNotIn("'BSD-3-Clause'", _read("tools/build.py"))

    def test_installer_shows_license_file(self):
        iss = _read("setup.iss")
        self.assertIn("LicenseFile=LICENSE", iss)


class DocsTests(unittest.TestCase):
    def test_readme_states_gplv3(self):
        readme = _read("README.md")
        self.assertIn("GPLv3", readme)
        self.assertIn(config.SOURCE_HOME, readme)
        self.assertNotIn("许可**：BSD-3-Clause", readme)

    def test_notices_explain_why_gpl(self):
        notices = _read("THIRD_PARTY_NOTICES.md")
        self.assertIn("GPLv3", notices)
        self.assertIn("PyQt6", notices)
        self.assertNotIn("Nibmark 本体以 **BSD-3-Clause** 发布", notices)

    def test_changelog_section_mentions_relicense(self):
        head = _read("CHANGELOG.md").split("\n## ")[1]
        self.assertIn("GPLv3", head)


class SourceHeaderTests(unittest.TestCase):
    def test_every_python_file_has_spdx_header(self):
        missing = []
        targets = [ROOT / "main.py"]
        for sub in ("nibmark", "tools", "tests"):
            targets.extend(sorted((ROOT / sub).glob("*.py")))
        for path in targets:
            if not path.is_file():
                continue
            head = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()[:5]
            if not any(SPDX in line for line in head):
                missing.append(path.relative_to(ROOT).as_posix())
        self.assertEqual(missing, [], f"这些文件缺 SPDX 头：{missing}")


class UiTests(unittest.TestCase):
    def test_help_menu_has_source_entry(self):
        # 帮助菜单在 menus.py 里建；口径是「整包代码里必须有这个入口」
        menus = _read("nibmark/menus.py")
        self.assertIn("获取源码", menus)
        self.assertIn("LICENSE_NAME", _read("nibmark/window.py"))

    def test_about_dialog_lists_license_and_source(self):
        window = _read("nibmark/window.py")
        self.assertIn("LICENSE_NAME", window)
        self.assertIn("SOURCE_HOME", window)


if __name__ == "__main__":
    unittest.main()
