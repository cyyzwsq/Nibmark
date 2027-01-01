# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""版本号一致性：程序内版本、安装包版本、CHANGELOG 段落必须是一个数。"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nibmark import config  # noqa: E402


def _read(name):
    return (ROOT / name).read_text(encoding="utf-8", errors="replace")


class VersionTests(unittest.TestCase):
    def test_looks_like_a_version(self):
        self.assertRegex(config.__version__, r"^\d+\.\d+\.\d+$")

    def test_setup_iss_matches_config(self):
        found = re.search(r'#define\s+AppVer\s+"([^"]+)"', _read("setup.iss"))
        self.assertIsNotNone(found, "setup.iss 里找不到 AppVer")
        self.assertEqual(found.group(1), config.__version__,
                         "setup.iss 的 AppVer 与 config.__version__ 不一致")

    def test_changelog_has_section_for_version(self):
        text = _read("CHANGELOG.md")
        self.assertIn(f"## {config.__version__}", text,
                      "CHANGELOG 里还没有当前版本的段落（发版前把「未发布」改正式版本号）")

    def test_changelog_section_is_not_unreleased(self):
        # 已经推了版本号，CHANGELOG 顶部就不该还挂着「未发布」
        text = _read("CHANGELOG.md")
        head = text.split("\n## ")[1]
        self.assertNotIn("未发布", head)


if __name__ == "__main__":
    unittest.main()
