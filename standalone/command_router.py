# -*- coding: utf-8 -*-
"""一句话入口：把自然语言映射到注册表命令名（纯关键词规则，不接模型）。

为什么不接模型：这句话的用途是「少点两下按钮」，不是开放对话。规则映射可离线、可解释、
零延迟；模型留给真正需要理解上下文的场合。无命中时返回 confidence=0 和可用命令清单，
由壳提示人选，不猜。

命令 id 用注册表真实值（`dialux.parse` 而不是 `parse`），壳拿到就能直接派发。
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

# 顺序即优先级：越具体的动作放越前（「送灯」不能被「布灯」抢走）
_RULES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("lamp.send", ("送灯", "导入 dialux", "导入dialux", "送进 dialux", "送进dialux")),
    ("lamp.pick", ("布灯", "选灯", "排灯", "灯具数量", "几盏灯", "灯光布置")),
    ("report.assemble_from_pdf", ("抽数", "报表 pdf", "报表pdf", "pdf 抽")),
    ("report.assemble", ("报告", "说明书", "导出方案", "出方案")),
    ("dialux.one_shot", ("一条龙", "全流程", "一键", "从头到尾")),
    ("dialux.overlay", ("核对图", "叠加图", "overlay")),
    ("dialux.inputs", ("stf", "建模输入", "输入文件", "dialux 输入")),
    ("dialux.parse", ("解析", "识别", "读图", "导入图纸", "图纸导入")),
)

AVAILABLE: Tuple[str, ...] = (
    "dialux.parse", "dialux.overlay", "dialux.inputs", "dialux.one_shot",
    "lamp.pick", "lamp.send", "report.assemble", "report.assemble_from_pdf",
)


def route(text: str) -> Dict[str, Any]:
    """一句话 → {command, params, confidence}；无命中时 command 为 None。"""
    raw = (text or "").strip()
    if not raw:
        return {"command": None, "params": {}, "confidence": 0.0, "available": list(AVAILABLE)}
    low = raw.lower()
    hits: List[Tuple[str, int]] = []
    for command, words in _RULES:
        matched = sum(1 for w in words if w.lower() in low)
        if matched:
            hits.append((command, matched))
    if not hits:
        return {"command": None, "params": {}, "confidence": 0.0, "available": list(AVAILABLE)}
    # 命中词多的优先；同分按规则顺序（前面的更具体）
    hits.sort(key=lambda item: -item[1])
    command, matched = hits[0]
    return {"command": command, "params": {}, "confidence": min(0.6 + 0.1 * matched, 0.95),
            "available": list(AVAILABLE)}
