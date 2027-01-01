# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""启动时显示的示例文档。"""

SAMPLE_DOC = r'''# Nibmark

markdown 桌面编辑器：多主题、代码高亮、公式、流程图、粘贴图片、查找替换。

## 1. 代码高亮

```python
from dataclasses import dataclass


@dataclass
class Doc:
    """一个极简文档对象"""
    title: str
    body: str = ""

    def words(self) -> int:
        return len(self.body.split())


if __name__ == "__main__":
    print(Doc("笔记", "hello world").words())
```

```javascript
const themes = ['default', 'github', 'nord'];
const pick = (n) => themes.find(t => t === n) ?? themes[0];
console.log(pick('nord'));
```

```sql
SELECT theme, count(*) AS uses
FROM notes
WHERE updated_at > now() - interval '7 days'
ORDER BY uses DESC;
```

## 2. 数学公式

行内：$E = mc^2$，$a^2 + b^2 = c^2$

$$
\int_{-\infty}^{+\infty} e^{-x^2}\,dx = \sqrt{\pi}
$$

## 3. Mermaid 流程图

```mermaid
flowchart TD
    A[开始] --> B{选择主题}
    B -- 亮色 --> C[Default / GitHub / Notion]
    B -- 暗色 --> D[Dracula / Nord / Mocha]
    C --> E[代码同步配色]
    D --> E
```

## 4. 表格与快捷键

| 功能 | 快捷键 |
| --- | --- |
| 加粗 | Ctrl+B |
| 斜体 | Ctrl+I |
| 行内代码 | Ctrl+E |
| 代码块 | Ctrl+Shift+C |
| 插入链接 | Ctrl+K |
| 插入表格 | Ctrl+Shift+T |
| 查找 / 替换 | Ctrl+F / Ctrl+H |

## 5. 任务清单

- [x] 在预览里点复选框
- [ ] 源码里的 `[ ]` / `[x]` 同步改写
- [ ] 同名任务按点击位置就近匹配

## 6. 自定义主题

- 自定义的 `.css` 放进 `themes/`，点「视图 → 重新加载主题」即可
- 代码配色放 `themes/highlight/主题名.css`，与主题同名自动匹配
- 打开文件夹后，左侧「文件」页双击 md 就能打开，目录可展开
'''
