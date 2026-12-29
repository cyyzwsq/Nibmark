# Nibmark 工程评审报告

评审日期：2026-12-29　│　版本：1.0.0　│　代码量：约 3,000 行源码 + 670 行测试

---

## 一、总体结论

架构清楚，职责拆分合理（`render` 纯逻辑、`images`/`files` 不依赖 Qt、`window` 只做界面装配），离线可用、安全清洗做得认真，测试和静态检查都能跑通（72 项测试全部通过，`ruff check .` 无告警）。

但存在 **1 个仓库级阻断问题** 和 **几个会影响真实功能的行为缺陷**，建议发布前修复。

| 级别 | 数量 | 说明 |
| --- | --- | --- |
| P0 阻断 | 1 | 版本库里缺了必需模块，干净克隆无法运行 |
| P1 功能缺陷 | 5 | README 宣称的功能实际失效或行为异常 |
| P2 改进建议 | 6 | 体验、可维护性、文档一致性 |

---

## 二、P0 — 必须修

### 1. `nibmark/files.py` 未纳入版本控制，干净克隆直接无法启动

- `nibmark/window.py:78` 有 `from .files import add_recent, read_text_file, write_text_file`，`nibmark/files.py` 是运行必需模块。
- 但 `git ls-files` 里没有它；`git status` 显示它是未跟踪文件。`tests/`、`pyproject.toml`、`setup.bat` 同样未跟踪。
- 这意味着从仓库重新拉取代码会得到 `ImportError`，且测试目录也缺失。
- 另外 `installer/Nibmark-Setup-1.0.0.exe`（116 MB）处于未跟踪状态，建议加入 `.gitignore` 避免误提交大二进制。

**建议**：提交 `nibmark/files.py`、`tests/`、`pyproject.toml`、`setup.bat`，并在 `.gitignore` 增加 `installer/`。

---

## 三、P1 — 功能缺陷

### 1. 多行选区按 Tab 缩进不生效（README 明确写了"Tab / Shift+Tab 多行缩进"）

- `nibmark/window.py:154-161`：判断条件用 `"\n" in cur.selectedText()`。
- Qt 的 `QTextCursor.selectedText()` 用 `U+2029`（段落分隔符）而不是 `\n` 分隔行，实测多行选区的 `selectedText()` 是 `'a\u2029b'`。
- 实测结果：选中两行按 Tab 后，整个选区被一个 `\t` 替换掉，内容被破坏，而不是逐行缩进。

**建议**：改用 `"\u2029" in cur.selectedText()`（或直接判断选区是否跨多个 block），并补一条走 `keyPressEvent` 的测试（现有 `test_indent_and_unindent_selected_lines` 直接调内部方法，绕过了真实按键路径，所以没测出来）。

### 2. 带 `#锚点` 的 http(s) 外链点击后没有反应

- `nibmark/window.py:244-250`：`if link_clicked and url.hasFragment():` 在 scheme 判断之前，先当成页内锚点去 `getElementById(url.fragment())`。
- 对 `https://example.com/page#section` 这类链接，页内找不到该 id，直接 `return False`，外链永远不会交给系统浏览器打开。
- 实测 `https://...` 带 fragment 的链接会走这条分支。

**建议**：把 fragment 锚点分支限定为同文档链接（如 `url.scheme() in ("", "about")` 或 `url.isLocalFile() and 与当前文档同路径`），外链优先按 scheme 分流。

### 3. "正文"格式化只处理选区所在的一行，且是选区的末行

- `nibmark/window.py:1158-1166` 只用 `cur.block()` 取单个 block 去前缀。
- 实测全选 `"## a\n## b"` 后执行"正文"，结果仍是 `"## a\nb"`——第一行没被处理。
- 与 `_line_prefix` 对多行逐行处理的约定不一致。

**建议**：复用 `_line_prefix("", ...)` 的逐行逻辑，对所有选中的行去掉前缀。

### 4. 有序列表再按一次无法取消编号（其他前缀都能切换）

- `nibmark/window.py:1084-1086`：`already` 的判断写了 `(not numbered) and all(...)`，numbered 模式恒为 False。
- 实测 `1./2./3.` 状态再按一次"有序列表"仍保持编号，而标题/引用/无序列表再按一次会取消。README 与测试（`test_multiline_format_commands_keep_line_breaks`）只覆盖了非 numbered 的取消场景。

**建议**：把 `already` 的判断改成对 `\d+[.)]\s+` 的正则匹配，使 numbered 也能切换。

### 5. 跨盘符图片的绝对路径链接在预览中大概率裂图

- `nibmark/images.py:65-72`：跨盘符时 `link_for` 返回 `D:/Pictures/a.png` 这样的 POSIX 形式；`window.py:1325-1327` 未保存文档时的回退路径同理写成 `as_posix()`。
- 在 HTML 里 `src="D:/Pictures/a.png"` 会被解析为 scheme 为 `d:` 的 URL，而不是本地文件。实测 `QUrl.fromLocalFile("C:/notes/").resolved(QUrl("D:/Pictures/a.png"))` 得到 `d:/Pictures/a.png`，`isLocalFile()` 为 False。
- 同时 `render.py:106` 的 `_safe_url` 把 `file:` 开头一律拦掉，所以也没法用 `file:///D:/...` 兜底。

**建议**：跨盘符时写成 `file:///D:/...` 并在 `_safe_url` 里对本地绝对路径放行（仅限 `img` 且盘符路径），或把链接统一转成以 `file://` 的绝对 URI。

> 注：该条基于 QUrl 解析行为推导，因本机 WebEngine 离屏渲染无法启动，未做端到端实测，建议在真机预览里确认一次。

---

## 四、P2 — 改进建议

1. **导出的 HTML 不是真正的"单文件"**（`render.py:473-481`、`window.py:1767-1780`）：样式内联了，但 KaTeX / Mermaid 仍以 `file:///D:/CODING/Nibmark/libs/...` 绝对路径引用，换机器或移动目录后公式/图表失效，与 README "HTML（单文件，含样式）"不符。建议导出时内联 CSS/JS 或复制资源到同目录。
2. **长前缀行再加前缀会插到缩进前面**：实测 `"  a"` 执行标题 2 得到 `"##   a"`（`window.py:1094` 直接 `prefix + line`），建议把前缀插在行首缩进之后。
3. **"插入链接"占位选中范围多了右括号**：`window.py:1122` 左移 9 格，实际选中 `https://)`（含右括号），应只选 `https://`。
4. **死代码/兼容别名**：`window.py:1191` 的 `toggle_find`、`window.py:415` 的 `outline_panel` 无任何调用方，可删除。
5. **文档数字不一致**：README 前文写"11 套内置主题"，第六节又写"内置的 10 套 CSS 主题"；`config.py`、`themes.py` 注释写 11 套，而 `themes/` 目录另带 10 个 CSS（运行时会作为"自定义"项出现，列表实际更长）。建议统一表述。
6. **保存路径细节**：`save_as_file` 未走 `_confirm_overwrite_external` 的 mtime 二次确认（`save_file` 有）；`open_recent_file` 清理失效记录后未 `sync()`，进程异常退出可能丢这次修改。

---

## 五、做得好的地方

- **安全清洗扎实**：`render.py:95-168` 用 HTMLParser 白名单重建标签，剥掉 `script/iframe/form` 等危险标签与 `on*` 事件属性；`_safe_url` 先剔除控制字符再判 scheme，挡住 `java\nscript:` 变形；只对 `img` 放行 `data:image/*`，并拦截 `file:`。测试也覆盖了 XSS 与 URL 清洗场景。
- **渲染管线设计好**：代码块/公式先抽成带随机 nonce 占位符再还原，避免下划线、星号被 Markdown 误吃；`_MATH_INLINE` 排除了货币 `$`；`_code_html` 做了 LRU 缓存；Markdown 实例与 Pygments formatter 全局复用。
- **离线与降级合理**：`libs/` 缺失自动回落 CDN；PyQt/WebEngine 在离屏测试下也能跑。
- **防丢稿机制完整**：原子写入 + Windows 权限重试、监听父目录避免占句柄、保存前 mtime 二次比对、防抖过滤无关文件变更。单测 `ExternalChangeGuardTests` 用桩对象覆盖了这些分支，思路正确。
- **UI 细节到位**：查找结果上限 2000 条防卡死、菜单与右上角按钮状态双向同步、增量更新只换 `<article>` 避免重载 2.7 MB 脚本。

---

## 六、验证方式

```bash
python -m pytest -q        # 72 passed（本次实测）
python -m ruff check .      # All checks passed
```

另外本次评审通过只读脚本实测了：多行 Tab 缩进失效、`fmt_paragraph` 多行只处理一行、有序列表无法取消、`replace_all` 空串替换、围栏闭合、图片链接清洗与 QUrl 解析、导出 HTML 资源引用、`files.py` 未纳入 git 等行为。

---

## 七、修复记录

已按评审结论完成 P0、P1 与 P2 全部条目的修复，`pytest` 89 项全部通过、`ruff check .` 无告警。

| 条目 | 修复方式 |
| --- | --- |
| P0：`files.py` 等未入库 | 补齐 `nibmark/files.py`、`tests/`、`pyproject.toml`、`setup.bat`，`.gitignore` 增加 `installer/` |
| P1-1 多行 Tab 缩进 | 改用选区是否跨 block 判断，不再依赖 `selectedText()` 的 `\u2029` 分隔符 |
| P1-2 带锚点外链 | 抽出 `classify_preview_link`，http(s) 优先于页内锚点分流 |
| P1-3 正文格式化 | 逐行去前缀，覆盖选区内所有行 |
| P1-4 有序列表切换 | 正则识别 `^\d+[.)]\s+`，再按一次可取消 |
| P1-5 跨盘符图片 | 新增 `absolute_link()` 输出根路径形式 `/D:/...`，预览可解析为本地文件 |
| P2-1 导出单文件 | 新增 `standalone_page_html()`：样式、KaTeX 字体（data URI）、KaTeX/Mermaid 脚本全部内联，导出后无 `file://` 与联网引用 |
| P2-2 缩进前缀位置 | 前缀插在行首缩进之后；前缀判断与取消同样忽略缩进 |
| P2-3 插入链接选区 | 只选中占位的 `https://`（8 字符），右括号不再入选区 |
| P2-4 死代码 | 删除 `toggle_find` 与 `outline_panel` 兼容别名 |
| P2-5 主题数表述 | README 统一为「11 套内置主题 + `themes/` 目录 CSS 主题」，说明其以「·自定义」项呈现 |
| P2-6 保存路径细节 | `save_as_file` 覆盖当前文件时也走 mtime 二次确认；失效最近记录清理后调用 `settings.sync()` |

> 说明：P2-1 的导出体积约 3.8 MB（Mermaid 脚本占 3.3 MB），换来完全离线可用。
