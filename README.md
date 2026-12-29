# Nibmark —— 本地桌面版 Markdown 编辑器

> **Nibmark** = nib（笔尖）+ mark（标记）。笔尖在纸上留下一道标记，就是写 Markdown 这件事本身。中文可叫「笔锋」。
>
> 当前版本 **1.0.0**。

一个纯本地运行的 Markdown 编辑器：左边是文件树 / 大纲，中间写源码，右边实时预览。菜单栏仿 VS Code，所有功能都能从菜单点。主题、代码高亮、公式、流程图全部离线。

---

## 一、先跑起来

**方式 1：双击 `启动.bat`**（Windows 最省事）

**方式 2：命令行**

```bash
pip install -r requirements.txt
python main.py
```

> 需要 Python 3.9+（已在 3.13 上测试）。首次启动会自动创建 `themes/` 和 `themes/highlight/` 目录。

---

## 二、功能清单

| 分类 | 内容 |
| --- | --- |
| 界面 | VSCode 风格菜单栏（文件 / 编辑 / 格式 / 段落 / 视图 / 帮助）+ 右上角快捷开关 |
| 布局 | 左（文件树 / 大纲）+ 中（源码）+ 右（预览）三栏，可拖动分割条；窗口大小、分栏比例、面板显隐都会记住 |
| 主题 | 11 套内置（Default、GitHub、Notion、Solarized 明暗、Catppuccin 明暗、Dracula、Gruvbox、Nord、One Dark）+ `themes/` 目录下的 CSS 主题 |
| 主题机制 | 界面、正文、代码、Mermaid、公式**同色系联动**；主题选择会自动记住 |
| 代码高亮 | Pygments 端侧着色，纯离线；每个代码块右上角带语言标签；未改动的代码块走 LRU 缓存不重算 |
| 公式 | KaTeX，支持 `$行内$`、`$$块级$$`、`\(...\)`、`\[...\]` |
| 图表 | Mermaid 流程图 / 时序图 / 甘特图等 |
| 编辑 | 加粗、斜体、删除线、行内代码、代码块、链接、图片、表格、引用、列表、H1~H3；列表回车自动续号、空项回车退出，Tab / Shift+Tab 多行缩进 |
| 文件与防丢稿 | 最近打开列表（记住 10 个）；**定时自动保存**（默认 30 秒，可关闭）；外部程序修改文件时干净缓冲区自动同步、有未保存修改时询问；保存前二次检查磁盘 mtime 防止误覆盖外部更改；原子写入防写坏文件；**拖 .md 到窗口直接打开** |
| 查找替换 | Ctrl+F / Ctrl+H，命中高亮 + 计数 + 上一个/下一个 + 全部替换 + 区分大小写 + **全词匹配** + **正则表达式**（替换支持 `\1` 分组引用） |
| 图片 | 粘贴截图 / 拖入 / 菜单插入，存放位置三种可选（见第四节），自动写相对路径 |
| 预览 | 增量更新：只换正文，不重载页面；公式 / 图表随内容重算，滚动位置保持；**源码与预览同步滚动** |
| 导出 | PDF（WebEngine 打印，A4 版面，等渲染完成再打印）、HTML（单文件，含样式） |
| 离线 | `libs/` 已内置 KaTeX 与 Mermaid，**完全不需要联网** |

### 菜单栏

仿 VSCode 的结构，所有功能都能在菜单里点到，菜单项右侧直接显示快捷键：

| 菜单 | 主要内容 |
| --- | --- |
| 文件 | 新建 / **新建文件夹** / 打开 / **打开文件夹** / 最近打开（最多 10 个） / 保存 / 另存为 / 导出 HTML / 导出 PDF / 打开主题文件夹 / 退出 |
| 编辑 | 撤销 / 重做 / 剪切 / 复制 / 粘贴 / 查找 / 替换 |
| 格式 | 加粗 / 斜体 / 删除线 / 行内代码 / 代码块 / 链接 / 图片 / 表格 |
| 段落 | 标题 1~3 / 引用 / 无序列表 / 有序列表 |
| 视图 | 侧边栏、预览、**同步滚动** 三个开关；主题快速切换；下一套主题；重新加载主题；**全屏**（F11）；重置布局 |
| 帮助 | 快捷键一览（F1）/ 关于 |

右上角还有两个小开关（侧栏 / 预览）和主题下拉框，和菜单里的勾选状态实时同步——任一边改了，另一边跟着变。

### 打开文件夹

`文件 → 打开文件夹…`（Ctrl+Shift+E）选一个目录，左侧栏会多出「文件」页：只显示 `.md` / `.markdown` / `.txt`，双击就在编辑器里打开，目录可展开。打开单个文件时，如果它在这个文件夹里，树里会自动选中它。

左侧栏顶部两个小按钮切换「文件」和「大纲」，互不干扰。没打开文件夹时，文件页显示一句提示，不会留空白。

### 新建文件夹与文件树右键菜单

仿 VS Code 的做法，和文件树配合使用：

- 先在菜单 **文件 → 新建文件夹…**，或在文件树里右键；
- 右键点到某个文件夹时，就在该文件夹里新建；点到文件时，在文件所在目录新建；点空白处在当前根目录新建；
- 名称会做校验：空名、`.` / `..`、含 `<>:"/\|?*` 或控制字符、以空格或句点结尾、Windows 保留名（CON、NUL、COM1 等）都会给出提示并原地重试，不会创建半成品；
- 建好后会自动展开父目录并选中新文件夹。

文件树右键菜单还提供：

- **新建文件…**：文件名省略后缀时自动补 `.md`，建好直接打开；
- **重命名…**：文件改名时自动保留原后缀；重命名会同步当前文档路径和「最近打开」记录；
- **移到回收站**：先确认再送入系统回收站，可恢复；不能删除当前打开的根文件夹；
- **在资源管理器中显示**、**复制路径**。

### 全屏

按 **F11** 或「视图 → 全屏」进入 / 退出全屏；全屏时再按 Esc 也能退出。

### 自动保存

`文件 → 设置…`（Ctrl+,）里可以开关自动保存并调整间隔（5～600 秒，默认 30 秒）。它只静默写回**已命名且已修改**的文档，不弹保存对话框；如果发现磁盘文件被其他程序改过，本轮会跳过并提示，不会覆盖外部内容。

### 拖放打开文档

把 `.md` / `.markdown` / `.txt` 文件拖到窗口任意位置即可直接打开（有未保存修改时会先询问）。拖入的内容里只要混有图片或其他文件，就仍按原来的方式插成图片或链接；一次拖多个文档只打开第一个，状态栏会提示其余未处理。

### 同步滚动

在「视图 → 同步滚动」开启后（默认开启），滚动左侧源码，右侧预览会按文档相对位置跟着移动；在预览里滚动，编辑器也会回到对应比例，双向都带防回环，不会互相打架。开关状态会记住。

### 快捷键

| 操作 | 快捷键 | 操作 | 快捷键 |
| --- | --- | --- | --- |
| 加粗 | Ctrl+B | 插入链接 | Ctrl+K |
| 斜体 | Ctrl+I | 插入表格 | Ctrl+Shift+T |
| 删除线 | Ctrl+Shift+X | 引用 | Ctrl+Shift+Q |
| 行内代码 | Ctrl+E | 无序列表 | Ctrl+Shift+U |
| 代码块 | Ctrl+Shift+C | 有序列表 | Ctrl+Shift+O |
| 标题 1/2/3 | Ctrl+1/2/3 | 插入图片 | Ctrl+Shift+I |
| 查找 | Ctrl+F | 替换 | Ctrl+H |
| 下一个 / 上一个 | F3 / Shift+F3（同 Ctrl+G / Ctrl+Shift+G） | 关闭查找 | Esc |
| 保存 / 另存为 | Ctrl+S / Ctrl+Shift+S | 导出 PDF | Ctrl+Shift+P |
| 显示/隐藏 侧栏 | Ctrl+Shift+1 | 显示/隐藏 预览 | Ctrl+Shift+2 |
| 打开文件夹 | Ctrl+Shift+E | 下一套主题 | Ctrl+Shift+] |
| 全屏 | F11 | 设置（图片位置） | Ctrl+, |
| 快捷键一览 | F1 | | |

---

## 三、目录结构

代码按职责拆成包，`main.py` 只是个启动壳：

```text
Nibmark/
├─ main.py                     启动入口（薄壳，转调 nibmark.app）
├─ nibmark/
│  ├─ __init__.py              版本号
│  ├─ config.py                路径、常量、偏好键名
│  ├─ themes.py                11 套内置主题 + 界面 QSS + CSS 工具
│  ├─ render.py                Markdown → HTML 管线（代码块/公式占位符保护）
│  ├─ images.py                图片落盘策略（存放位置、文件名、链接形式）
│  ├─ files.py                 文本读写：编码/BOM 识别、原子保存
│  ├─ settings_dialog.py       设置对话框
│  ├─ window.py                主窗口：三栏、菜单、文件树、查找替换
│  ├─ sample.py                启动示例文档
│  └─ app.py                   QApplication 装配
├─ tests/                      unittest 用例（渲染 / 图片 / 主题）
├─ requirements.txt            依赖
├─ pyproject.toml              测试与静态检查配置
├─ 启动.bat                    双击运行
├─ 打包exe.bat                 一键打包 exe
├─ libs/                       离线资源：katex + fonts + mermaid
├─ themes/                     ← 自定义主题放这里
│  ├─ your-theme.css
│  └─ highlight/               ← 自定义代码配色
│     └─ 示例模板.css
└─ assets/                     图片默认落点（在 md 文件旁边，可改）
```

---

## 四、图片存哪里（设置里可改）

`文件 → 设置…`（Ctrl+,）里的「图片」，三种存法任选：

| 存法 | 实际路径 | 适合 |
| --- | --- | --- |
| 文档同级 assets 目录（默认） | `note.md` → `assets/img_9f3a2c81de.png` | 最省事，整个目录拷走图片不丢 |
| 文档同名文件夹 | `note.md` → `note.assets/img_xxx.png` | 一篇文档一个文件夹，单独搬走方便 |
| 自定义目录 | 任意绝对路径，支持 `%USERPROFILE%` 变量 | 图片集中管理，笔记仓库可以只放 md |

文件名规则可选：随机短 ID（默认）、时间戳（按时间排序）、保留原文件名（粘贴的截图没有文件名，自动回落随机 ID）。

写进正文的链接会**自动算相对路径**；如果自定义目录在另一个盘符，会写成绝对路径，否则图片会裂。粘贴截图、拖入图片文件、`格式 → 插入图片` 三条路都走同一套规则。

---

## 五、自定义主题（核心玩法）

### 1. 直接用 Typora 主题

1. 菜单 **文件 → 打开主题文件夹**；
2. 把 Typora 的 `.css`（`%APPDATA%\Typora\themes\` 里那个）复制进来；
3. 点 **「视图 → 重新加载主题」**——下拉框立刻多一项 `xxx ·自定义`，**不用重启**。

### 2. Typora 主题的已知差异（重要）

| Typora 写法 | 在本编辑器里 | 说明 |
| --- | --- | --- |
| `#write { ... }` | 不生效 | 这是 Typora 的编辑区容器，本程序用 `article` / `body`，全局把 `#write` 替换成 `body` 即可 |
| `--bg-color` 等变量 | 部分生效 | 预览里的 `:root` 变量照常生效；取界面配色时也会读 `--bg` / `--bg-color`、`--fg` / `--text-color`、`--accent` 作为兜底 |
| CodeMirror 的代码配色 | 不生效 | 本程序代码块是 Pygments 的 `.highlight .k/.s/.c` 类，见下一节 |
| `@import` 网络字体 | 离线时失效 | 本地字体用相对路径放 `themes/` 下 |
| 图片背景 | 相对路径可用 | 加载主题时自动把 CSS 里的相对 `url(...)` 改写成相对该 `.css` 文件所在目录的绝对路径，不受文档位置影响 |

> 程序会尝试从 `body { background-color / color }`（支持 `#hex` 和 `rgb(...)`）里读取底色，自动判断明暗，用来给界面、Mermaid 配暗色还是亮色；强调色取 `--accent` 或链接颜色。如果主题 CSS 文件名和内置主题同名，会以 `custom:原名` 单独列一项，不会覆盖内置主题。

### 3. 自定义代码配色（自动同名匹配）

规则：选中主题 `dracula` → 优先用 `themes/highlight/dracula.css`；没有就用 `themes/highlight/default.css`；都没有就用内置 Pygments 配色。

```css
/* themes/highlight/dracula.css */
.highlight { background: transparent; }
.highlight .k  { color: #ff79c6; font-weight: 600; }   /* 关键字 */
.highlight .s  { color: #f1fa8c; }                      /* 字符串 */
.highlight .c  { color: #6272a4; font-style: italic; }  /* 注释 */
.highlight .nf { color: #50fa7b; }                      /* 函数名 */
```

改完点菜单 **视图 → 重新加载主题**，预览里的代码块立刻用新配色，不用重启。

完整的 token 对照表见 `themes/highlight/示例模板.css` 的注释。

---

## 六、打包成 exe

### 一键脚本

双击 `打包exe.bat`，或手动执行：

```bat
pip install pyinstaller
pyinstaller --noconfirm --windowed --name Nibmark ^
  --add-data "libs;libs" --add-data "themes;themes" --add-data "app.ico;." main.py
```

产物在 `dist\Nibmark\Nibmark.exe`，**整个 `Nibmark` 文件夹一起发**。

### 说明

- `--add-data "libs;libs"` 必须有，否则离线公式 / 流程图失效；
- `--add-data "themes;themes"` 用来打包 `themes/` 目录下的 CSS 主题（含示例高亮模板，会被放进 `_internal/themes` 作为只读主题加载）；这些 CSS 主题在列表里以「·自定义」项出现，与 11 套内置主题并存。用户往 exe 同级 `themes/`（或目录只读时的 `%APPDATA%\Nibmark\themes`）里放的主题也会一并加载，同名时后读的覆盖先读的；
- 代码里已经做了 `sys._MEIPASS` 兼容，`--onefile` 单文件模式也能找到 `libs`（但单文件启动慢、易被杀软误报，推荐目录版）；
- 精简体积可在干净虚拟环境里打包，避免混入无关库。

### 做成安装包（Setup.exe）

已编好的安装包：`Nibmark-Setup-1.0.0.exe`，115 MB（437 MB 运行时用 LZMA2 压到 115 MB）。

自己机器上重做一遍：

```bat
py -3 -m PyInstaller --noconfirm --windowed --name Nibmark ^
  --icon app.ico --exclude-module tkinter --exclude-module PIL ^
  --add-data "libs;libs" --add-data "themes;themes" main.py

rem 删掉 DevTools 调试资源，省 84 MB
del /q dist\Nibmark\_internal\PyQt6\Qt6\resources\qtwebengine_devtools_*

rem 优先使用 PATH 中的 ISCC，也兼容默认安装位置
where ISCC.exe >nul 2>nul
if not errorlevel 1 (
  ISCC.exe setup.iss
) else if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" (
  "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" setup.iss
) else (
  "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe" setup.iss
)
```

安装包特性：

| 项 | 说明 |
| --- | --- |
| 权限 | 免管理员安装（`PrivilegesRequired=lowest`），默认 `%LOCALAPPDATA%\Programs\Nibmark` |
| 快捷方式 | 开始菜单必装，桌面可选 |
| 文件关联 | 可选，`.md` 双击用本程序打开（写 HKCU，不动系统关联） |
| 卸载 | 自带卸载程序，注册表与文件清干净；**用户主题不会被删除** |
| 数据位置 | 程序目录可写时主题在 `themes/`；装在只读目录时自动改用 `%APPDATA%\Nibmark\themes` |

---

## 七、开发与测试

```bash
pip install -r requirements.txt
python -m unittest discover -s tests    # 或者 pytest
ruff check .                            # 可选：静态检查（配置见 pyproject.toml）
```

用例覆盖：Markdown 管线（随机占位符防碰撞、围栏/公式/行内代码边界、货币 `$` 排除、HTML 白名单与 URL 清洗）、图片落盘路径（三种存放位置 + 命名 + 链接）、文本读写（BOM / UTF-16 / GB18030 识别与原子写入）、主题表与自定义 CSS 解析（颜色解析、`url()` 改写、QSS 渲染），以及离屏模式下的编辑器列表续号、多行格式化、缩进和替换逻辑。

改完 `window.py` 建议手动过一遍：打开文件、粘贴截图、查找替换、切主题、导出 PDF、关掉再开（窗口大小与分栏会记住）。

---

## 八、常见问题

**Q：预览空白 / 公式不渲染？**
A：确认 `libs/` 里三个文件都在（`katex.min.css`、`katex.min.js`、`mermaid.min.js`）。缺失时程序会自动改用 CDN，那时必须联网。

**Q：粘贴图片提示"先保存文档"？**
A：放在文档旁边的两种存法需要文档路径来算位置，先保存一次即可；如果已经在 `文件 → 设置` 里配好了自定义目录，新文档不保存也能粘贴图片（首次插入写绝对路径）。

**Q：exe 启动闪退？**
A：在该目录打开命令行运行 `Nibmark.exe`，看报错信息；多数是 `libs` 没打进去或 Python 环境混杂。

**Q：主题列表里没出现我的 css？**
A：确认文件后缀是 `.css`，并且放在 `themes/` 根目录（不是 `themes/highlight/`），然后点「视图 → 重新加载主题」。

**Q：想换默认启动主题？**
A：切一次就会记住（存在系统注册表的 `QSettings` 里），下次自动恢复。

---

## 九、技术说明

- Markdown 渲染：`markdown` 库（`extra` + `toc` + `sane_lists`），实例与 Pygments formatter / lexer 全局复用
- 代码高亮：Pygments 在 Python 端编译成带 token class 的 HTML，配色由 CSS 决定，所以换主题只换 CSS，极快；`_code_html` 加了 256 条 LRU 缓存，打字触发重算时跳过未变化的代码块
- 预览：`QWebEngineView.setHtml()`，`file://` 基址，配合 `LocalContentCanAccessFileUrls` 让本地 `libs` 与本地图片都能加载
- **增量更新**：正文或主题没变时，只通过 JS 替换 `<article>` 的内 HTML 并重跑公式 / 图表，不再整页重载（省掉 2.7 MB 脚本的重复解析，也不会闪一下）；换主题、换文档、导出 PDF 这类需要整页重排的场景才走 `setHtml`
- 大纲锚点取自 `toc_tokens` 的真实 id，点击可精准跳转
- 防抖 280ms 渲染；内容与主题都没变时直接跳过渲染；整页重载前先读滚动位置，重载后恢复
- 导出 PDF：等预览更新且 JS 端 `mermaid.run` 与 `document.fonts.ready` 都完成（带 15 秒兜底超时）再 `printToPdf`；页面按 A4、12 mm 页边距输出，并套用 `@media print` 白底样式
- 预览链接拦截：外部 http(s) 链接交给系统浏览器，页内 `#锚点` 平滑滚动，相对 `.md` 链接直接在编辑器里打开（有未保存改动会先询问），禁止预览内弹窗和网页跳转
- 窗口大小、分栏比例、侧栏与预览的显隐都记在 `QSettings` 里，「视图 → 重置布局」可一键复原；最近打开的 10 个文件也记在 `QSettings` 里
- 外部修改防护：`QFileSystemWatcher` 监听当前文件所在目录（不占文件句柄，300ms 防抖后用磁盘 mtime 过滤无关文件变动），本地干净时自动重载，本地有未保存修改时弹窗让用户选「重新加载 / 保留当前」；保存前还会再比对一次磁盘 `st_mtime_ns`，外部改过就先确认再覆盖
