# Nibmark 1.4.0

一次「不改用法、只改内里」的重构版：功能行为与 1.3.0 一致，改动集中在代码结构和两处界面细节。

## 变更

- **查找栏选项改成按钮**：区分大小写 / 全词 / 正则 从三个复选框换成 `Aa` / `全词` / `正则` 的可切换小按钮，与侧栏「文件夹搜索」完全一致（顺序、文案、tooltip 都对齐）；两个输入框都加了清除按钮。
- **`window.py` 拆分**：5423 行 → 1434 行（减少 74%），按职责拆成 19 个模块，窗口类只保留三栏骨架、对话框入口与模块间协调。

## 下载

- `Nibmark-Setup-1.4.0.exe`（95.3 MB）：Windows 安装包，含卸载、许可页与版本信息。
- `SHA256SUMS.txt`：安装包校验值。

```
7acbbc2a536de34532a6892c1a8216c4aef4b900aab100a0805816dc6e765e1e  Nibmark-Setup-1.4.0.exe
```

## 许可

GPL-3.0-or-later。本版本二进制对应的源码见 tag `v1.4.0`：
https://github.com/cyyzwsq/Nibmark/tree/v1.4.0 （Gitee 镜像：https://gitee.com/cyyzwsq/nibmark/tree/v1.4.0 ）
第三方组件与其分发义务见仓库根目录 `THIRD_PARTY_NOTICES.md`。

完整改动记录见 `CHANGELOG.md`。
