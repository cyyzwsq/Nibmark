# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os
import unittest
from pathlib import Path

from nibmark.single import (
    encode_payload,
    notify_running_instance,
    parse_payload,
    resolve_target,
    server_name,
)


class ServerNameTests(unittest.TestCase):
    def test_name_is_stable_and_prefixed(self):
        name = server_name()
        self.assertTrue(name.startswith("nibmark-"))
        self.assertEqual(name, server_name())

    def test_illegal_characters_are_replaced(self):
        old = {k: os.environ.get(k) for k in ("USERNAME", "USER")}
        try:
            os.environ["USERNAME"] = '张三\\李四/倒 "引号"'
            os.environ.pop("USER", None)
            name = server_name()
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.assertTrue(name.startswith("nibmark-"))
        self.assertNotIn('"', name)
        self.assertNotIn("/", name)
        self.assertNotIn("\\", name)


class PayloadTests(unittest.TestCase):
    def test_roundtrip_keeps_unicode_and_cwd(self):
        argv = ["笔记/第一章.md", "a b.md"]
        line = encode_payload(argv, cwd=r"D:\写作")
        self.assertTrue(line.endswith("\n"))
        self.assertEqual(parse_payload(line), (argv, r"D:\写作"))

    def test_empty_message_is_ignored(self):
        self.assertEqual(parse_payload(""), ([], None))
        self.assertEqual(parse_payload("   \n"), ([], None))

    def test_broken_json_is_ignored(self):
        self.assertEqual(parse_payload("not json"), ([], None))
        self.assertEqual(parse_payload('{"argv": "x"}'), ([], None))
        self.assertEqual(parse_payload("[1,2]"), ([], None))

    def test_argv_items_are_coerced_to_str(self):
        argv, cwd = parse_payload(json.dumps({"argv": [1, None], "cwd": ""}))
        self.assertEqual(argv, ["1", "None"])
        self.assertIsNone(cwd)

    def test_first_line_wins_when_extra_data_appended(self):
        line = encode_payload(["a.md"], cwd=".")
        self.assertEqual(parse_payload(line + "garbage\n"), (["a.md"], "."))


class ResolveTargetTests(unittest.TestCase):
    def test_relative_path_uses_sender_cwd(self):
        got = resolve_target(["章.md"], r"D:\书")
        self.assertEqual(Path(got), Path(r"D:\书") / "章.md")

    def test_absolute_path_is_kept(self):
        target = str(Path.cwd() / "绝对.md")
        self.assertEqual(resolve_target([target], r"D:\别处"), target)

    def test_no_argv_returns_none(self):
        self.assertIsNone(resolve_target([], r"D:\书"))
        self.assertIsNone(resolve_target(None, None))


class NoRunningInstanceTests(unittest.TestCase):
    def setUp(self):
        # 开发机上常常真开着一个 Nibmark，占着 nibmark-<用户> 这个名字；
        # 换成一次性的实例名，才能稳定断言「没人监听时安静返回 False」。
        self._old = os.environ.get("NIBMARK_INSTANCE")
        os.environ["NIBMARK_INSTANCE"] = f"unit-test-{os.getpid()}-{id(self)}"

    def tearDown(self):
        if self._old is None:
            os.environ.pop("NIBMARK_INSTANCE", None)
        else:
            os.environ["NIBMARK_INSTANCE"] = self._old

    def test_notify_returns_false_without_server(self):
        # 单元测试环境里没有窗口在监听，应当安静地返回 False
        self.assertFalse(notify_running_instance(["x.md"], timeout_ms=50))


class InstanceNameOverrideTests(unittest.TestCase):
    def setUp(self):
        self._old = os.environ.get("NIBMARK_INSTANCE")

    def tearDown(self):
        if self._old is None:
            os.environ.pop("NIBMARK_INSTANCE", None)
        else:
            os.environ["NIBMARK_INSTANCE"] = self._old

    def test_override_replaces_user_name(self):
        os.environ["NIBMARK_INSTANCE"] = "second"
        self.assertEqual(server_name(), "nibmark-second")

    def test_override_is_sanitized(self):
        os.environ["NIBMARK_INSTANCE"] = r"a\b c"
        self.assertEqual(server_name(), "nibmark-a_b_c")

    def test_empty_override_falls_back_to_user(self):
        os.environ["NIBMARK_INSTANCE"] = ""
        self.assertNotEqual(server_name(), "nibmark-")


if __name__ == "__main__":
    unittest.main()
