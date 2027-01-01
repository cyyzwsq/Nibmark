# 第三方组件与许可

Nibmark 本体以 **GNU 通用公共许可证第 3 版（GPLv3，或你选择的任何更新版本）** 发布，
完整条款见仓库根目录 `LICENSE`。下面列出运行、构建与文档中实际使用到的第三方组件。
各组件的版权与许可归其作者所有，完整许可文本以各项目仓库中的 `LICENSE` 为准。

## 为什么是 GPLv3

界面与预览基于 PyQt6，而 PyQt6 是 **GPLv3 / 商业双授权**。只要还用它，分发二进制就必须
整体遵循 GPLv3——所以本项目直接把整包定在 GPLv3，源码与二进制一起提供，不再有授权缺口。
（另两条路是购买 Riverbank 商业授权、或迁到 LGPL 的 PySide6，本项目都没走。）

## 运行时依赖

| 组件 | 版本范围 | 许可 | 用途 |
| --- | --- | --- | --- |
| [PyQt6](https://pypi.org/project/PyQt6/) | >=6.6,<7 | **GPLv3**（本项目按其条款分发） | 桌面界面、WebEngine 预览 |
| [Qt 6](https://www.qt.io/) | 随 PyQt6 | LGPLv3 / GPLv3 / 商业授权（本项目按 GPLv3 使用） | Qt 运行库 |
| [Python-Markdown](https://python-markdown.github.io/) | >=3.5,<4 | BSD-3-Clause | Markdown → HTML |
| [Pygments](https://pygments.org/) | >=2.17,<3 | BSD-2-Clause | 代码高亮 |
| [pypdf](https://pypdf.readthedocs.io/) | >=4.0,<7 | BSD-3-Clause | 导出 PDF 后补页码（可选） |

## 随包分发的离线资源（`libs/`）

| 组件 | 许可 | 说明 |
| --- | --- | --- |
| [KaTeX](https://katex.org/) 0.16.11（`katex.min.js`、`katex.min.css`、`fonts/`） | MIT | 公式渲染；随附字体按 KaTeX 仓库的字体说明使用 |
| [Mermaid](https://mermaid.js.org/) 10.9.1（`mermaid.min.js`） | MIT | 流程图 / 时序图 / 甘特图 |

## 开发期工具（不随安装包分发）

| 组件 | 许可 | 用途 |
| --- | --- | --- |
| [pytest](https://pytest.org/) | MIT | 测试 |
| [Ruff](https://docs.astral.sh/ruff/) | MIT | 静态检查 |
| [PyInstaller](https://pyinstaller.org/) | GPLv2 + 启动器例外 | 打包 exe |
| [Inno Setup](https://jrsoftware.org/isinfo.php) | 自有许可（允许免费分发） | 生成安装包 |

## 分发时的义务（GPLv3）

1. **二进制必须配上源码**：发布 `.exe` / 安装包时，同时提供完全对应的源码——同一版本
   的仓库（GitHub <https://github.com/cyyzwsq/Nibmark>、Gitee
   <https://gitee.com/cyyzwsq/nibmark>）或在下载页挂同一份源码包即可；
2. **保留声明**：不得移除 `LICENSE`、`THIRD_PARTY_NOTICES.md` 以及界面里
   「帮助 → 开源组件与许可」的说明；
3. **改动也要开源**：如果你修改了 Nibmark 并分发，修改部分同样按 GPLv3 提供源码；
4. **无担保**：GPLv3 第 15、16 条明确不提供担保，分发者自行承担风险；
5. 安装包许可页与程序内都能打开 `LICENSE` 全文，用户装之前就能读到条款。
