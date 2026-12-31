# 第三方组件与许可

Nibmark 本体以 **BSD-3-Clause** 发布（见仓库根目录 `LICENSE`）。下面列出运行、构建与
文档中实际使用到的第三方组件。各组件的版权与许可归其作者所有，完整许可文本以各项目
仓库中的 `LICENSE` 为准。

## 运行时依赖

| 组件 | 版本范围 | 许可 | 用途 |
| --- | --- | --- | --- |
| [PyQt6](https://pypi.org/project/PyQt6/) | >=6.6,<7 | **GPLv3 或 Riverbank 商业授权** | 桌面界面、WebEngine 预览 |
| [Qt 6](https://www.qt.io/) | 随 PyQt6 | LGPLv3 / GPLv3 / 商业授权 | Qt 运行库 |
| [Python-Markdown](https://python-markdown.github.io/) | >=3.5,<4 | BSD-3-Clause | Markdown → HTML |
| [Pygments](https://pygments.org/) | >=2.17,<3 | BSD-2-Clause | 代码高亮 |
| [pypdf](https://pypdf.readthedocs.io/) | >=4.0,<7 | BSD-3-Clause | 导出 PDF 后补页码（可选） |

> **PyQt6 的授权需要单独处理**：PyQt6 采用 GPLv3 / 商业双授权。以二进制形式分发
> Nibmark 时，必须整体遵循 GPLv3，或持有 Riverbank 的商业授权。仅以 BSD-3-Clause
> 发布源码不构成对二进制分发的授权。发布前请确认走哪条路径（见 `PRODUCT_REVIEW.md`）。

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

## 分发时的义务

1. 安装包与程序内都要能找到本文件（`帮助 → 开源组件与许可`，安装包许可页）；
2. 不得移除 `LICENSE` 与各第三方组件中的版权声明；
3. 若选择 GPLv3 路线，需要在下载页同时提供对应源码。
