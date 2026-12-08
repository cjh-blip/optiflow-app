# -*- coding: utf-8 -*-
"""样例元数据的契约：层高是"假设"还是"实测"，必须一眼可辨。

为什么值得单独一套
------------------
208 的层高在历史上有过 **2.8 / 3.8 / 3.98 / 4.0** 四个值，而且每一个都能在某个
文档里找到"出处"。2026-11-26 逐个核过：

* **2.8** —— 来自 2026-07-24 的旧周报，标注"现场实测"，但同一张表把房间写成
  `6m × 3m`、`~18m²`；真实房间是 `11.9 × 8.78 m`、`104.5 m²`。**整张表是错的**，
  2.8 不可采信。
* **3.8** —— 原 `208会议室.evo`（2026-06-22）里手输的值。
* **3.98** —— `数据分析摘要_20260630.md`「高安装高度（3.98 m）」与
  `_归档/scripts/ppt_info.json`「长11.9m×宽8.78m×高3.98m」。**与正确的房间尺寸
  同源**，出现在交付文档与汇报 PPT 源文件里，最可信。
* **4.0** —— 2026-08 建模说明把它四舍五入成 "4.000"（并误记原值为 3.900）。

这四条互相矛盾，只有 3.98 站得住。但更重要的是：**它们全都是工程记录值，
没有一条是现场实测。** 所以 `ceiling_height_verified` 必须保持 false，
任何把它当实测往下传的改动都要被这套测试挡住。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SAMPLES = Path(__file__).resolve().parent.parent / "standalone" / "samples"
SAMPLE_208 = SAMPLES / "208_真实工程回归" / "sample.json"
SAMPLE_BASELINE = SAMPLES / "会议室_规则8x6_300lx" / "sample.json"


def _load(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ 208 真实工程

def test_208_ceiling_is_398_not_400() -> None:
    """208 取 3.98：这是唯一与正确房间尺寸同源的记录值。"""
    d = _load(SAMPLE_208)
    assert d["ceiling_height"] == pytest.approx(3.98)


def test_208_ceiling_is_not_verified() -> None:
    """工程记录值 ≠ 实测。永远不能标 verified。"""
    d = _load(SAMPLE_208)
    assert d["ceiling_height_verified"] is False


def test_208_source_mentions_the_evidence() -> None:
    """出处必须能追到具体文档，否则下次又得重新考古。"""
    src = _load(SAMPLE_208)["ceiling_height_source"]
    for token in ("数据分析摘要", "3.98"):
        assert token in src, f"层高出处缺 {token}"


def test_208_source_warns_about_the_28_myth() -> None:
    """2.8 那条误记必须被显式否掉，否则以后还会被翻出来。

    它不是"另一个可能"，而是**错的**——那份周报把 104.5 m² 的房间记成 18 m²。
    """
    src = _load(SAMPLE_208)["ceiling_height_source"]
    assert "2.8" in src
    assert "不可采信" in src


def test_208_lists_the_other_candidate_values() -> None:
    """三个候选值都要留档，别再各自为政地重新发现一遍。"""
    alt = _load(SAMPLE_208)["ceiling_height_alternatives"]
    assert set(alt) == {"4.0", "3.8", "2.8"}
    assert "不可采信" in alt["2.8"]


# ------------------------------------------------------------------ 产品基线

def test_baseline_is_marked_synthetic() -> None:
    """规则 8×6 是合成样例，它的 4.0 不代表任何现场。"""
    d = _load(SAMPLE_BASELINE)
    assert d["ceiling_height_is_synthetic"] is True
    assert d["ceiling_height_verified"] is False


def test_baseline_source_says_it_is_not_a_real_room() -> None:
    src = _load(SAMPLE_BASELINE)["ceiling_height_source"]
    assert "不是真实房间" in src or "合成" in src


def test_baseline_does_not_borrow_208_value() -> None:
    """基线取整数 4.0，不跟 208 的 3.98 走——否则别的项目会带上 208 的特征。"""
    assert _load(SAMPLE_BASELINE)["ceiling_height"] == pytest.approx(4.0)


# ------------------------------------------------------------------ 全局兜底

def test_default_ceil_h_is_documented_as_assumption() -> None:
    """core.DEFAULT_CEIL_H 的注释必须说清"这是假设"，并解释为何不是 3.98。"""
    src = (Path(__file__).resolve().parent.parent
           / "standalone" / "core.py").read_text(encoding="utf-8")
    idx = src.find("DEFAULT_CEIL_H = 4.0")
    assert idx > 0
    head = src[max(0, idx - 1200):idx]
    assert "假设" in head
    assert "3.98" in head, "注释里要写明 208 的记录值是 3.98，避免被误改"


# ------------------------------------------------------------------ 一致性

def test_both_samples_declare_the_field() -> None:
    """两个样例都必须显式声明层高与来源，不许留空让代码去猜。"""
    for p in (SAMPLE_208, SAMPLE_BASELINE):
        d = _load(p)
        assert "ceiling_height" in d, p
        assert isinstance(d.get("ceiling_height_source"), str) and d["ceiling_height_source"]
        assert d["ceiling_height_verified"] is False, p

# ------------------------------------------------------------------ 壳侧的「不猜」保证
# 解析器的缺省层高现在是 4.0（dc，2026-12-08 用户定；此前是 2.8，与壳侧 4.0 不一致——
# 两个缺省值就是两处看不见的假设），且解析时会把它标进 `_meta.ceil_h_source`
# （"default" = 吃了缺省，"config" = 调用方给了数）。壳侧这一层管的是另一件事：
# **别把缺省值当用户输入**。`_run_parse_config(None)` 把 `default_ceil_h` 从配置里 pop 掉
# （解析器于是吃缺省 4.0 并在 _meta 里记 "default"），`_task_from_ir` 再按
# `core.DEFAULT_CEIL_H` 记一条「按 X m 假设」——假设必须写进 TaskSpec，不能只活在默认值里。
# 两条各钉一个测试。
# 用子进程跑：本仓顶层也有一个 `core` 包（平台仓 src/core），同进程里谁先 import 谁占坑，
# 这种顺序依赖不该让测试去猜。

STANDALONE = Path(__file__).resolve().parent.parent / "standalone"

_CONFIG_RUNNER = """
import json, sys
sys.path.insert(0, {standalone!r})
import core
assert str(core.__file__).endswith("core.py"), core.__file__
import app
out = {{
    "default": core.DEFAULT_CEIL_H,
    "none_cfg_has_key": "default_ceil_h" in app._run_parse_config(None),
    "given_cfg_value": app._run_parse_config(3.98).get("default_ceil_h"),
}}
print(json.dumps(out, ensure_ascii=False))
"""

_TASK_RUNNER = """
import json, sys
sys.path.insert(0, {platform_src!r})
sys.path.insert(0, {standalone!r})          # 必须在平台 src 之前：两边都有 core 包
import core
assert str(core.__file__).endswith("core.py"), core.__file__
import app
ir_path = {ir_path!r}
def spec(**kw):
    s = app._task_from_ir(ir_path, flux=3000.0, target_lux=300.0, **kw)
    return {{"height": s.spaces[0].geometry.height,
             "assumptions": list(s.extra["assumptions"])}}
print(json.dumps({{"no_hint": spec(), "explicit": spec(ceil_h=3.98)}}, ensure_ascii=False))
"""


def _subprocess_json(code: str) -> dict:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"        # 子进程按本机 locale 输出会解码失败（同 cross_parser_parity 的教训）
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=180, env=env)
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_parse_config_hands_no_default_ceiling_to_the_parser() -> None:
    """不给层高时，交给解析器的配置里**没有** default_ceil_h；给了，只有调用方那个数。

    「没有这个键」是关键：解析器因此吃自己的缺省（4.0）并在 `_meta.ceil_h_source` 记
    "default"，与「用户显式给了 4.0」（记 "config"）分得开——两个来源的值可以相同，能把
    它们分开的只有这个标记。而「按 X m 假设」那句由 `_task_from_ir` 按
    `core.DEFAULT_CEIL_H` 写进 `TaskSpec.extra["assumptions"]`（见下一条），报告才说得出口径。
    """
    got = _subprocess_json(_CONFIG_RUNNER.format(standalone=str(STANDALONE)))
    assert got["default"] == pytest.approx(4.0)
    assert got["none_cfg_has_key"] is False
    assert got["given_cfg_value"] == pytest.approx(3.98)


def test_task_spec_carries_the_ceiling_assumption(tmp_path: Path) -> None:
    """按假设算出来的层高必须带出任务（TaskSpec.extra["assumptions"]），不许藏在默认值里。"""
    if not os.environ.get("GUANGSHU_OPTIFLOW"):
        pytest.skip("需要 GUANGSHU_OPTIFLOW 指向平台仓（import optiflow.ir）")
    ir = {"storeys": [{"spaces": [{
        "id": "R1", "name": "WALLRING_000_E18_2DF7",
        "polygon": [[0.0, 0.0], [8.0, 0.0], [8.0, 6.0], [0.0, 6.0]],
    }]}]}
    ir_path = tmp_path / "ir.json"
    ir_path.write_text(json.dumps(ir), encoding="utf-8")

    got = _subprocess_json(_TASK_RUNNER.format(
        standalone=str(STANDALONE),
        platform_src=os.path.join(os.environ["GUANGSHU_OPTIFLOW"], "src"),
        ir_path=str(ir_path),
    ))
    # IR 没写 ceil_h（正确路径：解析器没被塞缺省值）→ 按 core.DEFAULT_CEIL_H 假设，且留痕
    assert got["no_hint"]["height"] == pytest.approx(4.0)
    assert any("未指定层高" in a and "4.0 m" in a for a in got["no_hint"]["assumptions"])
    # 用户显式给 3.98 → 用它，且不再假装是假设
    assert got["explicit"]["height"] == pytest.approx(3.98)
    assert not any("未指定层高" in a for a in got["explicit"]["assumptions"])

