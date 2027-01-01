# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""命名工作区：保存/读取多个根目录与活动根目录。"""
import json
import os
import tempfile
from pathlib import Path


def save_workspace(path, roots, active=None):
    target = Path(path)
    payload = {
        "version": 1,
        "roots": [str(Path(root)) for root in (roots or [])],
        "active": str(Path(active)) if active else "",
    }
    parent = target.parent
    parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.",
                                    suffix=".tmp", dir=str(parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return target


def load_workspace(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("version") != 1:
        raise ValueError("不是受支持的 Nibmark 工作区文件")
    roots = raw.get("roots")
    if not isinstance(roots, list):
        raise ValueError("工作区根目录列表无效")
    out = [str(Path(x)) for x in roots if isinstance(x, str) and x]
    active = raw.get("active")
    active = str(Path(active)) if isinstance(active, str) and active else ""
    return out, active
