# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
import re
import unittest

from nibmark.locate import SourceIndex, match_task, normalize, plain_text, task_lines
from nibmark.render import render_markdown


class NormalizeTests(unittest.TestCase):
    def test_all_whitespace_is_dropped(self):
        self.assertEqual(normalize(" 一 二\n\t三\u3000四 "), "一二三四")

    def test_none_and_empty(self):
        self.assertEqual(normalize(None), "")
        self.assertEqual(normalize(""), "")


class SourceIndexTests(unittest.TestCase):
    DOC = (
        "# 标题\n"          # 0
        "\n"                # 1
        "第一段正文。\n"      # 2
        "\n"                # 3
        "第二段**带强调**的文字。\n"  # 4
        "\n"                # 5
        "- 列表项一\n"        # 6
        "- 列表项二\n"        # 7
        "\n"                # 8
        "```python\n"       # 9
        "print('嗨')\n"     # 10
        "```\n"             # 11
    )

    def test_paragraph_line(self):
        idx = SourceIndex(self.DOC)
        self.assertEqual(idx.find("第一段正文。"), 2)
        self.assertEqual(idx.find("第二段带强调的文字。"), 4)

    def test_wrapped_paragraph_matches_across_lines(self):
        text = "这一句在源码里\n被换行拆开了"
        idx = SourceIndex(text)
        self.assertEqual(idx.find("这一句在源码里被换行拆开了"), 0)

    def test_list_and_code(self):
        idx = SourceIndex(self.DOC)
        self.assertEqual(idx.find("列表项二"), 7)
        self.assertEqual(idx.find("print('嗨')"), 10)

    def test_duplicate_text_prefers_nearest_ratio(self):
        text = "\n".join(["重复的句子。"] * 5)
        idx = SourceIndex(text)
        self.assertEqual(idx.find("重复的句子。", 0.0), 0)
        self.assertEqual(idx.find("重复的句子。", 0.5), 2)
        self.assertEqual(idx.find("重复的句子。", 1.0), 4)

    def test_missing_returns_none(self):
        idx = SourceIndex(self.DOC)
        self.assertIsNone(idx.find("这句根本不存在"))
        self.assertIsNone(idx.find(""))
        self.assertIsNone(SourceIndex("").find("任何"))

    def test_crlf_is_handled(self):
        idx = SourceIndex("甲\r\n\r\n乙\r\n")
        self.assertEqual(idx.find("乙"), 2)

    def test_inline_markup_split_falls_back_to_short_prefix(self):
        idx = SourceIndex("这是**重点**内容，别错过。")
        self.assertEqual(idx.find("这是重点内容，别错过。"), 0)


class RenderRoundTripTests(unittest.TestCase):
    def test_rendered_paragraph_text_finds_source_line(self):
        src = "# 开篇\n\n正文第一段。\n\n带**强调**的第二段。\n\n> 引用一句\n"
        body, _ = render_markdown(src)
        paras = re.findall(r"<p>(.*?)</p>", body, re.S)
        plain = [re.sub(r"<[^>]+>", "", p) for p in paras]
        idx = SourceIndex(src)
        self.assertEqual(idx.find(plain[0]), 2)
        self.assertEqual(idx.find(plain[1]), 4)

    def test_toc_anchor_and_heading_line_stay_in_sync(self):
        from nibmark.render import heading_lines
        src = "# 甲\n\n正文\n\n## 乙\n\n正文\n"
        _, toc = render_markdown(src)
        heads = heading_lines(src)
        self.assertEqual(len(heads), len(toc))
        idx = SourceIndex(src)
        for (level, title, _anchor), (hlevel, htext, line) in zip(toc, heads):
            self.assertEqual((level, title), (hlevel, htext))
            self.assertEqual(idx.find(title), line - 1)


class TaskLineTests(unittest.TestCase):
    DOC = (
        "# 清单\n"                 # 0
        "\n"                       # 1
        "- [ ] 买牛奶\n"            # 2
        "- [x] 写周报\n"            # 3
        "1. [ ] 交稿\n"              # 4
        "  - [X] 子任务\n"           # 5
        "- 普通列表项\n"             # 6
        "\n"                       # 7
        "```md\n"                  # 8
        "- [ ] 代码块里的示例\n"      # 9
        "```\n"                    # 10
        "- [ ] 最后一条\n"           # 11
    )

    def test_collects_only_task_items(self):
        tasks = task_lines(self.DOC)
        self.assertEqual([t.line for t in tasks], [2, 3, 4, 5, 11])

    def test_checked_states(self):
        tasks = task_lines(self.DOC)
        self.assertEqual([t.checked for t in tasks], [False, True, False, True, False])

    def test_marker_column_points_at_state_char(self):
        tasks = task_lines(self.DOC)
        self.assertEqual(self.DOC.split("\n")[2][tasks[0].col], " ")
        self.assertEqual(self.DOC.split("\n")[3][tasks[1].col], "x")
        self.assertEqual(self.DOC.split("\n")[5][tasks[3].col], "X")

    def test_text_excludes_marker(self):
        tasks = task_lines(self.DOC)
        self.assertEqual(tasks[0].text, "买牛奶")

    def test_crlf(self):
        tasks = task_lines("- [ ] 甲\r\n- [x] 乙\r\n")
        self.assertEqual([t.line for t in tasks], [0, 1])


class MatchTaskTests(unittest.TestCase):
    DOC = (
        "- [ ] 重复的任务\n"
        "- [ ] 另一件事\n"
        "- [ ] 重复的任务\n"
    )

    def test_exact_match_by_text(self):
        tasks = task_lines(self.DOC)
        hit = match_task(tasks, "另一件事", 0.0)
        self.assertEqual(hit.line, 1)

    def test_duplicates_choose_nearest_ratio(self):
        tasks = task_lines(self.DOC)
        self.assertEqual(match_task(tasks, "重复的任务", 0.9).line, 2)
        self.assertEqual(match_task(tasks, "重复的任务", 0.0).line, 0)

    def test_markup_in_source_is_ignored(self):
        tasks = task_lines("- [ ] 带**强调**的条目\n")
        self.assertIsNotNone(match_task(tasks, "带强调的条目", 0.0))
        self.assertIsNotNone(match_task(tasks, "带**强调**的条目", 0.0))

    def test_no_match_returns_none(self):
        tasks = task_lines(self.DOC)
        self.assertIsNone(match_task(tasks, "不存在", 0.5))
        self.assertIsNone(match_task(tasks, "", 0.5))
        self.assertIsNone(match_task([], "任何", 0.5))

    def test_plain_text_strips_links_and_emphasis(self):
        self.assertEqual(plain_text("看[文档](a.md)里的**重点**"), "看文档里的重点")


if __name__ == "__main__":
    unittest.main()
