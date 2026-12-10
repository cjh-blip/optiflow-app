# -*- coding: utf-8 -*-
"""配置组：一条有序的行动表 + 每一步的前置体检。

口径（2026-12-01 定，来自 BetterGI 的对照与 cjh 的判断）：

1. **从第 N 步开始 = 切片，不是状态恢复。** 跳过的行动不重放，也不假装做过。
   借鉴的是 BetterGI 的 `SkipToStartTask`：指针 + 切片，不校验前半段。
2. **`need` 必须机器可验。** 验不了就记 `warn`，不记 `ok`——「进程在」不等于
   「工程已加载」，这事在 2026-11-30 的 120 秒里已经吃过一次。2026-12-08 把这条
   拆成两个事实：`window`（主窗口在，可由 `find_dialux_hwnd` 验）与 `project`
   （工程真载入，**永远验不了**，只会是 warn）。
3. **跳过的行动在回执里标 `skipped`，绝不标 `done`。** 交付物要能看出「本次从哪接入」。

本模块只做判定（纯函数），不碰 HTTP、不碰 DIALux：给一份 facts，回一份体检单。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence


@dataclass(frozen=True)
class Action:
    """一个行动：做什么、需要什么事实、产出什么事实。"""

    id: str
    label: str
    need: tuple[str, ...]
    produces: str
    hint: str


#: 行动表。顺序即执行顺序；`need` 写的是**事实**，不是「上一步」——
#: 这样从任何一步接入都只体检它真正依赖的东西。
ACTIONS: tuple[Action, ...] = (
    Action("parse", "解析图纸", ("dxf",), "ir",
           "先填布局图路径（.dxf）"),
    Action("inputs", "生成 DIALux 输入", ("ir",), "stf",
           "先解析：没有 IR 就拿不到房间轮廓与净高"),
    Action("launch", "启动 DIALux", ("evo",), "window",
           "先填 DIALux 工程路径（.evo）"),
    Action("import", "导入型号", ("window", "project", "ies"), "model",
           "DIALux 要开着工程，并且填了要导入的 .ies"),
    Action("place", "按方案落灯", ("window", "project", "ir"), "placed",
           "先解析出灯位并生成落灯方案；DIALux 要开着工程"),
    Action("readout", "算完读数", ("window", "project"), "metrics",
           "DIALux 没开：先启动并打开工程"),
    Action("deliver", "出报告交付", ("metrics",), "zip",
           "还没有实测数据：先算完读数"),
)

ACTION_IDS: tuple[str, ...] = tuple(a.id for a in ACTIONS)

#: 事实的中文名，报错时给人看
FACT_LABELS: Dict[str, str] = {
    "dxf": "布局图（.dxf）",
    "evo": "DIALux 工程（.evo）",
    "ies": "灯型号（.ies）",
    "ir": "解析产物 IR",
    "stf": "DIALux 输入（STF）",
    "dialux_ready": "DIALux 已开着工程",      # 旧复合事实，壳仍在喂它（见下面的桥）
    "window": "DIALux 主窗口在",
    "project": "工程已载入（.evo 真的开着）",
    "model": "型号已进灯具目录",
    "placed": "灯已落在图纸坐标",
    "metrics": "实测数据",
    "zip": "交付包",
}

#: 这些事实当前**无法机器验证**。它们只会是 warn，永远不该是 ok。
#: `project` 在这里是刻意的：能查到 hwnd 只证明窗口在，证不了工程真载入——
#: 2026-11-30 那 120 秒就是「进程在」被当成「就绪」。
UNVERIFIABLE: frozenset[str] = frozenset({"model", "placed", "project"})

#: 新事实 ← 旧键的桥：壳（`app.py._group_facts`）今天只喂 `dialux_ready`。
#: 旧键只在调用方**没给**新键时才生效，语义按同一份证据解释（None＝没验，False＝没有）。
_LEGACY_FACT_ALIASES: Dict[str, str] = {"window": "dialux_ready",
                                        "project": "dialux_ready"}


def action(action_id: str) -> Action:
    for a in ACTIONS:
        if a.id == action_id:
            return a
    raise KeyError(f"未知行动：{action_id}；可选：{'、'.join(ACTION_IDS)}")


def planned(from_id: Optional[str]) -> List[Action]:
    """从 `from_id` 起（含）到表尾的行动；`None` 表示从头跑一条龙。"""
    if not from_id:
        return list(ACTIONS)
    ids = [a.id for a in ACTIONS]
    if from_id not in ids:
        raise KeyError(f"未知起点：{from_id}；可选：{'、'.join(ACTION_IDS)}")
    return list(ACTIONS[ids.index(from_id):])


def skipped(from_id: Optional[str]) -> List[Action]:
    """本次被切片跳过的行动——回执里要如实列出，不能当它们做过。"""
    if not from_id:
        return []
    plan = {a.id for a in planned(from_id)}
    return [a for a in ACTIONS if a.id not in plan]


def verdict(fact: str, ok: Optional[bool], detail: str = "") -> dict:
    """一条体检结论。`ok=None` 是 warn：验证不了，但也不拦。"""
    return {
        "fact": fact,
        "label": FACT_LABELS.get(fact, fact),
        "ok": ok,
        "level": "ok" if ok is True else ("warn" if ok is None else "fail"),
        "detail": detail,
    }


def preflight(a: Action, facts: Dict[str, Optional[bool]],
              details: Optional[Dict[str, str]] = None) -> dict:
    """按 `need` 逐项体检。

    返回 `{ok, checks, missing}`：`missing` 是**硬缺**（ok=False），
    warn 不阻断——但会带出去，让界面能说「这一项没验」。
    """
    details = details or {}
    checks = []
    missing = []
    for fact in a.need:
        if fact in UNVERIFIABLE:
            checks.append(verdict(fact, None, details.get(fact, "无法机器验证")))
            continue
        state = facts.get(fact)
        legacy = _LEGACY_FACT_ALIASES.get(fact)
        if fact not in facts and legacy:      # 老调用方只给复合事实，别让它变成「没填」
            state = facts.get(legacy)
        checks.append(verdict(fact, state, details.get(fact) or details.get(legacy or "", "")))
        if state is False:
            missing.append(fact)
    return {"ok": not missing, "checks": checks, "missing": missing}


def describe_missing(a: Action, missing: Iterable[str]) -> str:
    """把缺项翻成一句人话 + 下一步点哪里。"""
    names = "、".join(FACT_LABELS.get(m, m) for m in missing)
    return f"「{a.label}」还缺：{names}。{a.hint}"


def summarize(plan: Sequence[Action], skip: Sequence[Action]) -> dict:
    """给回执用的摘要：本次跑哪些、跳过哪些。"""
    return {
        "plan": [a.id for a in plan],
        "skipped": [{"id": a.id, "label": a.label} for a in skip],
        "entry": plan[0].id if plan else None,
    }
