# 发版流程

本文件是 Nibmark 出包与发布的唯一操作手册。改代码之外的任何步骤都以这里为准；
如果实际操作与本文件不一致，先改本文件，再改流程。

## 0. 发版前检查

```bash
python -m pytest                 # 全绿（Windows 上用 QT_QPA_PLATFORM=offscreen）
python -m ruff check .           # All checks passed
git status --short               # 工作区干净
```

CI（`.github/workflows/ci.yml`）在 Windows + Python 3.10 / 3.12 上跑同样的三件事。
推完分支等 CI 变绿再打 tag，避免把红的提交做成「正式版」。

## 1. 版本号：只改两个地方

| 位置 | 字段 |
| --- | --- |
| `nibmark/config.py` | `__version__ = "x.y.z"` |
| `setup.iss` | `#define AppVer "x.y.z"` |

`tools/build.py` 会读这两处并比对，不一致直接 `SystemExit`，不会产出「版本号自相矛盾」的包。
改完顺手在 `CHANGELOG.md` 顶部补一节 `## x.y.z — YYYY-MM-DD`，写清楚**用户能感知到的变化**（不是提交列表）。

## 2. 出包

```bash
python tools/build.py            # 或双击 setup.bat
```

一次完成：清目录 → PyInstaller（走 `Nibmark.spec`）→ 裁掉用不到的 Qt 运行时 → 复制
`LICENSE` / `THIRD_PARTY_NOTICES.md` → Inno Setup 出安装包。

| 产物 | 说明 |
| --- | --- |
| `dist/Nibmark/` | 免安装目录版，整个文件夹一起发，`Nibmark.exe` 在里面 |
| `installer/Nibmark-Setup-x.y.z.exe` | 安装包（需要本机装有 Inno Setup 6） |

常用开关：

- `--no-installer`：只出 `dist/`（没装 Inno Setup 时用这个）；
- `--keep-build`：保留 `build/`，排查 PyInstaller 问题用；
- `--full`：不裁 Qt 运行时，回到完整体积（怀疑裁剪误删东西时用来对照）；
- `--no-sw-opengl`：再删约 20 MB 的软件 OpenGL 兜底（极老显卡/虚拟机可能因此黑屏）。

`installer/`、`dist/`、`build/` 都在 `.gitignore` 里，二进制不进版本库。

## 3. 冒烟：先在本机跑一遍产物

不要只信 `python main.py`。装好的包和源码运行环境不同（Qt 运行时被裁过、资源走
`_MEIPASS`），至少要确认这几件事：

1. 双击 `dist/Nibmark/Nibmark.exe` 能起来，标题栏是 `未命名.md - Nibmark`；
2. 打开一篇带公式、Mermaid、代码块、图片的文档，预览正常；
3. 命令面板里导出一次 PDF，页数、页码、图片都在；
4. 中文输入法下打字、粘贴网页内容（应转成 Markdown）、拖入一张截图（应落盘并压缩）；
5. 关掉再开，会话恢复回到上次打开的文档。

## 4. 校验值

发布前对安装包算 SHA256，和安装包一起放出去：

```powershell
Get-FileHash installer\Nibmark-Setup-x.y.z.exe -Algorithm SHA256 |
  ForEach-Object { $_.Hash.ToLower() + "  Nibmark-Setup-x.y.z.exe" } |
  Out-File -Encoding ascii installer\SHA256SUMS.txt
```

`SHA256SUMS.txt` 只覆盖安装包，不进版本库（在 `.gitignore` 的 `installer/` 下），
随 Release 附件一起上传。

## 5. 打 tag 与推送

两个远端都要推：`origin` 是 Gitee（主），`github` 是 GitHub（镜像）。

```bash
git tag -a vx.y.z -m "Nibmark x.y.z"
git push origin master && git push origin vx.y.z
git push github master && git push github vx.y.z
```

tag 名带 `v` 前缀（`v1.4.0`），版本号本身不带（`1.4.0`）。

## 6. Release

GitHub 与 Gitee 各建一个 Release，标题用 `Nibmark x.y.z`，正文直接取 `CHANGELOG.md`
对应那一节。附件放两个：

- `Nibmark-Setup-x.y.z.exe`（主下载）
- `SHA256SUMS.txt`

GPLv3 的义务是「分发二进制时必须能拿到对应源码」，所以 Release 正文里要写一句：

> 本版本二进制对应源码见 tag `vx.y.z`（https://github.com/cyyzwsq/Nibmark/tree/vx.y.z ），
> 亦可从 Gitee 镜像获取；许可见 `LICENSE`（GPL-3.0-or-later）。

## 7. 发完之后

- 确认 `CHANGELOG.md` 的日期、`config.py`、`setup.iss`、tag 名、安装包文件名五处版本号一致；
- 在 README 的下载段落确认指向最新版（若 README 里写死了版本号）；
- 把这一版遇到的坑补进本文件（比如新的 Qt 运行时依赖、Inno Setup 行为变化）。

## 附：本机环境

| 依赖 | 位置 / 版本 |
| --- | --- |
| Python | `D:\SOFTWARE\Python3.13\python.exe` |
| Inno Setup 6 | 默认装在 `%LOCALAPPDATA%\Programs\Inno Setup 6`，`tools/build.py` 会自动找 |
| 打包工具链 | `requirements-dev.txt`（PyInstaller 等） |

试跑测试时的注意事项：`QT_QPA_PLATFORM=offscreen` 下**不要**构造主窗口（会 `0xC0000409`
崩溃，历史遗留问题），窗口级验证一律走真实桌面启动。
