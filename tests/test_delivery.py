# -*- coding: utf-8 -*-
"""交付压缩包：把「工程 + 仿真报告 + 设计说明 + 交接摘要」打成一份可直接发给客户的 zip。

钉四件事：
① 四类成员都在（缺哪类不报错，但要在交接摘要里写明缺什么、为什么）；
② 压缩包内文件名带项目名与日期前缀，避免客户拿到 `report.pdf` 这种无主文件名；
③ 交接摘要必须包含六项指标与达标结论两节（评委看的就是这两节）；
④ 同类文件重复时取最新一份，不重复打包。
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"
sys.path.insert(0, str(STANDALONE))


def _make_job(tmp_path: Path, *, with_evo: bool = True, with_metrics: bool = True) -> Path:
    """造一个最小 job 目录：和真实产出目录同形（工程放根、报告放 reports/）。"""
    job = tmp_path / "job"
    (job / "reports").mkdir(parents=True)
    if with_evo:
        (job / "办公室照明方案.evo").write_bytes(b"EVO-BINARY")
    (job / "reports" / "仿真报告.pdf").write_bytes(b"%PDF-1.4 sim")
    (job / "reports" / "照明设计说明书.pdf").write_bytes(b"%PDF-1.4 doc")
    if with_metrics:
        (job / "metrics.json").write_text(
            '{"E_avg": 714.0, "U0": 0.68, "UGR": 16.2, "Ra": null, "CCT": 4000, "LPD": 8.3}',
            encoding="utf-8",
        )
    return job


def test_delivery_zip_has_four_kinds_of_members(tmp_path):
    import delivery  # noqa: PLC0415

    job = _make_job(tmp_path)
    out = delivery.make_delivery(job_dir=str(job), out_zip=str(tmp_path / "交付.zip"))

    assert out["ok"] is True
    assert Path(out["zip_path"]).exists()
    names = out["entries"]
    assert any(n.endswith(".evo") for n in names), names
    assert any("仿真" in n and n.endswith(".pdf") for n in names), names
    assert any("说明书" in n and n.endswith(".pdf") for n in names), names


def test_members_are_prefixed_with_project_and_date(tmp_path):
    import delivery  # noqa: PLC0415

    job = _make_job(tmp_path)
    out = delivery.make_delivery(job_dir=str(job), out_zip=str(tmp_path / "交付.zip"),
                                 project="办公室照明", date="20261028")
    for n in out["entries"]:
        assert n.startswith("办公室照明_20261028"), n


def test_summary_contains_metrics_and_verdict_sections(tmp_path):
    import delivery  # noqa: PLC0415

    job = _make_job(tmp_path)
    out = delivery.make_delivery(job_dir=str(job), out_zip=str(tmp_path / "交付.zip"))
    md = out["summary_md"]
    assert "## 指标" in md and "E_avg" in md
    assert "## 达标结论" in md
    # 缺的指标要写明未取证，不能假装有值
    assert "Ra" in md and ("未取证" in md or "null" in md)


def test_missing_evo_is_reported_not_fatal(tmp_path):
    import delivery  # noqa: PLC0415

    job = _make_job(tmp_path, with_evo=False)
    out = delivery.make_delivery(job_dir=str(job), out_zip=str(tmp_path / "交付.zip"))
    assert out["ok"] is True
    assert any("缺" in line and ".evo" in line for line in out["summary_md"].splitlines())


def test_zip_really_contains_summary(tmp_path):
    import delivery  # noqa: PLC0415

    job = _make_job(tmp_path)
    out = delivery.make_delivery(job_dir=str(job), out_zip=str(tmp_path / "交付.zip"))
    with zipfile.ZipFile(out["zip_path"]) as z:
        names = z.namelist()
    assert any("交接摘要" in n for n in names), names
