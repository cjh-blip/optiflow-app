# -*- coding: utf-8 -*-
"""IES 身份链契约：用户选的灯 == 送进 DIALux 的灯。

为什么值得单独一套
------------------
2026-12-09 的真实选灯快照里，``ies_path`` 与 ``ies_sha256`` **两个字段都在、值全是 null**。
字段在却永远是空，等于「看着有身份，实际证明不了」。后果不是学术问题：
报告里的照度可以来自另一份 IES，而没有任何东西能发现这件事。

这套测试钉住三件事：

1. 灯库清单必须给出真实指纹（sha256），不是占位；
2. 指纹不一致 / 缺失 / 文件不存在，**三种情况都要各自给人话**，不能合并成一句；
3. 候选清单落盘时带指纹与来源，交付时能核对。
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

STANDALONE = Path(__file__).resolve().parent.parent / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))


@pytest.fixture()
def app_module(tmp_path, monkeypatch):
    import app  # noqa: PLC0415

    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    return app


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_catalog_carries_real_fingerprints(app_module) -> None:
    """26 件里每一件都要有指纹，且与磁盘上的文件算出来的一致。"""
    items = app_module._lamp_catalog({"limit": 26})["items"]
    assert len(items) == 26
    missing = [i["sku"] for i in items if not i.get("ies_sha256")]
    assert not missing, f"这些条目没有指纹：{missing}"
    for row in items[:5]:
        assert row["ies_sha256"] == _sha(Path(row["ies_path"]))


def test_verify_passes_on_same_file(app_module) -> None:
    row = app_module._lamp_catalog({"limit": 1})["items"][0]
    got = app_module._verify_ies_fingerprint(row["ies_path"], row["ies_sha256"])
    assert got["ok"] is True and got["sha256"] == row["ies_sha256"]


def test_verify_rejects_swapped_file(app_module, tmp_path) -> None:
    """文件被换成另一份 → 必须拒绝，并同时给出两边指纹（可核对差别）。"""
    f = tmp_path / "lamp.ies"
    f.write_text("IESNA:LM-63-2002\nfirst version\n", encoding="utf-8")
    original = _sha(f)
    f.write_text("IESNA:LM-63-2002\nsecond version\n", encoding="utf-8")

    got = app_module._verify_ies_fingerprint(f, original)
    assert got["ok"] is False
    assert got["code"] == "fingerprint_mismatch"
    assert got["expected"] == original
    assert got["actual"] == _sha(f)
    assert "不能送进 DIALux" in got["message"]


def test_three_failure_modes_are_distinguishable(app_module, tmp_path) -> None:
    """缺文件 / 没指纹 / 不一致 是三种事，各说各的，不许合并。"""
    f = tmp_path / "lamp.ies"
    f.write_text("IESNA:LM-63-2002\n", encoding="utf-8")
    codes = {
        app_module._verify_ies_fingerprint(tmp_path / "nope.ies", "a" * 64).get("code"),
        app_module._verify_ies_fingerprint(f, "").get("code"),
        app_module._verify_ies_fingerprint(f, "b" * 64).get("code"),
    }
    assert codes == {"ies_missing", "fingerprint_missing", "fingerprint_mismatch"}


def test_candidates_file_records_fingerprint_and_source(app_module) -> None:
    """候选清单必须带指纹与来源；不带就是「清单」，不是可核对的「身份记录」。"""
    row = app_module._lamp_catalog({"limit": 1})["items"][0]
    got = app_module._lamp_candidates({"skus": [row["sku"]]})
    assert got["ok"] is True, got
    doc = json.loads(Path(got["path"]).read_text(encoding="utf-8"))
    item = doc["items"][0]
    assert item["ies_sha256"] == row["ies_sha256"]
    assert "ies_path" in item and item["ies_path"]
    assert doc["kind"] == "lamp_candidates"


def test_import_is_refused_before_starting_when_fingerprint_differs(app_module, tmp_path) -> None:
    """导入动作在起线程前就该被指纹闸拦下（不是跑起来才失败）。"""
    f = tmp_path / "lamp.ies"
    f.write_text("IESNA:LM-63-2002\n", encoding="utf-8")
    with pytest.raises(ValueError) as exc:
        app_module._start_real_job("import_luminaire",
                                   {"ies": str(f), "ies_sha256": "c" * 64})
    assert "不能送进 DIALux" in str(exc.value)
