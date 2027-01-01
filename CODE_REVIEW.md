# Nibmark 1.0.0 代码评审记录（存档）

评审日期：2026-12-29　│　版本：1.0.0

> 这是一份**历史存档**：记录 1.0.0 那一次评审发现的问题与修复方式，全部条目已在
> 1.0.0 → 1.1.0 期间修复。
>
> **引用方式说明**：原始版本按 `window.py:123` 这样的行号定位，但窗口代码在 1.4.0
> 的拆分中已按职责分到十几个模块，行号全部失效。这里统一改写成「模块.函数」，
> 无论后面再怎么拆文件都仍然有效。新的产品向评审见 `PRODUCT_REVIEW.md`，
> 出包流程见 `RELEASING.md`。

## 一、总体结论

架构清楚，职责拆分合理（`render` 纯逻辑、`images` / `files` 不依赖 Qt、`window` 只做界面装配），离线可用、安全清洗做得认真。

但当时存在 **1 个仓库级阻断问题** 和 **几个会影响真实功能的行为缺陷**，全部建议发布前修复，实际也在 1.1.0 前修完了。

| 级别 | 数量 | 说明 |
| --- | --- | --- |
| P0 阻断 | 1 | 版本库里缺了必需模块，干净克隆无法运行 |
| P1 功能缺陷 | 5 | README 宣称的功能实际失效或行为异常 |
| P2 改进建议 | 6 | 体验、可维护性、文档一致性 |

## 二、P0 — 必须修

### 1. `nibmark/files.py` 未纳入版本控制，干净克隆直接无法启动

- 主窗口 `from .files import add_recent, read_text_file, write_text_file`，`files.py` 是运行必需模块，但当时不在 `git ls-files` 里；`tests/`、`pyproject.toml`、`setup.bat` 同样未跟踪。
- 后果：从仓库重新拉取代码会得到 `ImportError`，测试目录也缺失。
- 另外当时 `installer/Nibmark-Setup-1.0.0.exe`（116 MB）处于未跟踪状态。

**处理**：把所有必需文件入库，`.gitignore` 增加 `installer/`、`build/`、`dist/`。

## 三、P1 — 功能缺陷

### 1. 多行选区按 Tab 缩进不生效（README 明写「Tab / Shift+Tab 多行缩进」）

- 当时的判断条件用 `"\n" in cur.selectedText()`；Qt 的 `QTextCursor.selectedText()` 用 `U+2029` 分隔行，实测多行选区是 `'a\u2029b'`，条件永远为假。
- 后果：选中两行按 Tab，整个选区被一个 `\t` 替换，内容被破坏。

**处理**：`editor.py::Editor._indent_selected_lines` 改为按「选区是否跨 block」判断，不再依赖分隔符；并补了一条走 `keyPressEvent` 的测试（旧测试直接调内部方法，绕过了真实按键路径，所以没测出来）。

### 2. 带 `#锚点` 的 http(s) 外链点击后没有反应

- 当时的代码把 `url.hasFragment()` 判断放在 scheme 判断之前，先当页内锚点去找 `getElementById`；找不到就 `return False`，外链永远不会交给系统浏览器。

**处理**：抽出纯函数 `findtools.py::classify_preview_link`，明确「外链优先于页内锚点」，并对 `allow / anchor / external / open_local / open_doc / block` 六种动作做了单测。

### 3. 「正文」格式化只处理选区末行

- 当时只用 `cur.block()` 取单个 block 去前缀，全选 `"## a\n## b"` 执行「正文」后仍是 `"## a\nb"`，第一行没处理。

**处理**：`formats.py::FormatMixin._line_prefix` 统一逐行处理，`fmt_paragraph` 复用它。

### 4. 有序列表再按一次无法取消编号

- 当时 `already` 的判断写成 `(not numbered) and all(...)`，numbered 模式恒为 False：标题/引用/无序列表再按一次能取消，有序列表不能。

**处理**：`formats.py` 用 `^\d+[.)]\s+` 正则识别有序前缀，再按一次可取消；测试补了 numbered 的取消场景。

### 5. 跨盘符图片的绝对路径链接在预览中大概率裂图

- `images.py::link_for` 跨盘符时返回 `D:/Pictures/a.png` 这种 POSIX 形式，HTML 里会被解析成 scheme 为 `d:` 的 URL，`isLocalFile()` 为 False；而 `render._safe_url` 又把 `file:` 一律拦掉，没法兜底。

**处理**：新增 `images.py::absolute_link()` 输出根路径形式 `/D:/...`，预览可解析为本地文件，并有单测。

## 四、P2 — 改进建议

1. **导出的 HTML 不是真正的「单文件」**：当时样式内联了，但 KaTeX / Mermaid 仍以 `file:///...` 绝对路径引用，换机器就失效。
   → 已实现 `render.py::standalone_page_html()`：样式、KaTeX 字体（data URI）、KaTeX / Mermaid 脚本全部内联，导出后无 `file://` 与联网引用。代价是体积约 3.8 MB（Mermaid 脚本占 3.3 MB）。
2. **长前缀行再加前缀会插到缩进前面**（`"  a"` → `"##   a"`）：已改为前缀插在行首缩进之后，前缀判断与取消同样忽略缩进。
3. **「插入链接」占位选区多了右括号**：`paste_ops.py::_insert_link` 改为只选中占位的 `https://`（8 字符）。
4. **死代码 / 兼容别名**：`toggle_find`、`outline_panel` 已删除。
5. **文档数字不一致**（11 套 vs 10 套主题）：README 统一为「内置主题 + 随包 `themes/*.css` + 我的主题」三段表述，不再写死数量。
6. **保存路径细节**：`fileops.py::save_as_file` 覆盖当前文件时也走 mtime 二次确认；失效的最近记录清理后补 `settings.sync()`。

## 五、做得好的地方（当时确认的）

- **安全清洗扎实**：`render.py` 用 `HTMLParser` 白名单重建标签，剥掉 `script/iframe/form` 等危险标签与 `on*` 事件属性；`_safe_url` 先剔除控制字符再判 scheme，挡住 `java\nscript:` 变形；只对 `img` 放行 `data:image/*`。测试覆盖 XSS 与 URL 清洗。
- **渲染管线设计好**：代码块/公式先抽成带随机 nonce 的占位符再还原，避免下划线、星号被 Markdown 误吃；`_MATH_INLINE` 排除货币 `$`；`_code_html` 带 LRU 缓存；Markdown 实例与 Pygments formatter 全局复用。
- **离线与降级合理**：`libs/` 缺失自动回落 CDN。
- **防丢稿机制完整**：原子写入 + Windows 权限重试、监听父目录避免占句柄、保存前 mtime 二次比对、防抖过滤无关文件变更。
- **UI 细节到位**：查找结果高亮上限 2000 条防卡死（现在是 `find_ops.MAX_HIGHLIGHT`）、菜单与按钮状态双向同步、增量更新只换 `<article>` 避免重载 2.7 MB 脚本。

## 六、验证方式

```bash
python -m pytest        # 本次实测 486 passed
python -m ruff check .   # All checks passed
```

当时的评审还用只读脚本实测了多行 Tab 缩进、`fmt_paragraph` 多行处理、有序列表切换、`replace_all` 空串替换、围栏闭合、图片链接清洗与 QUrl 解析、导出 HTML 资源引用、`files.py` 是否入库等行为。

## 七、修复记录

P0、P1 与 P2 全部条目已在 1.0.0 → 1.1.0 之间修完，当时 `pytest` 89 项全过、`ruff` 无告警。上表逐条给出了当前的实现位置，可用来核对「这条到底还在不在」。
