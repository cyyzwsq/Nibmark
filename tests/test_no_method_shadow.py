# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""静态守卫：类的实例属性不能和同名方法打架。

`self.theme_label = QLabel()` 这样的属性一旦和 `def theme_label(self)` 重名，
实例化后方法就被属性盖掉，调用时抛 `'QLabel' object is not callable`——
2026-12-31 的主题分组改动正是踩了这个坑，单测当时没覆盖到菜单构建。
"""
import ast
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "nibmark"


def _self_attributes(node):
    """收集类里所有 `self.x = ...` 的属性名（含嵌套方法内部）。"""
    names = set()
    for sub in ast.walk(node):
        if not isinstance(sub, ast.Attribute):
            continue
        if not isinstance(sub.ctx, ast.Store):
            continue
        if isinstance(sub.value, ast.Name) and sub.value.id == "self":
            names.add(sub.attr)
    return names


def _method_names(node):
    return {child.name for child in node.body
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))}


def collisions(path):
    """返回 [(类名, 冲突名), ...]。"""
    src = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(src, filename=str(path))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for name in sorted(_method_names(node) & _self_attributes(node)):
            found.append((node.name, name))
    return found


class MethodShadowTests(unittest.TestCase):
    def test_no_attribute_shadows_method(self):
        problems = []
        for path in sorted(PACKAGE.glob("*.py")):
            for cls, name in collisions(path):
                problems.append(f"{path.name}: {cls}.{name} 既是方法又被赋值成属性")
        self.assertEqual(problems, [], "属性与方法重名会让方法调用失败：\n" + "\n".join(problems))

    def test_theme_label_is_a_method_not_a_widget_name(self):
        """主题名取法必须可调用；状态栏那个是 theme_label 控件，两者不能混。"""
        from nibmark.window import NibmarkWindow

        self.assertTrue(callable(NibmarkWindow._theme_label))
        self.assertNotIn("theme_label", NibmarkWindow.__dict__)


if __name__ == "__main__":
    unittest.main()
