# -*- coding: utf-8 -*-
"""Task 5.2：双壳 tools/ 共享文件逐字节 SHA-256 一致性门禁。"""
from __future__ import annotations

import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
STANDALONE_TOOLS = HERE / "standalone" / "tools"
HANA_TOOLS = HERE / "optiflow-plan-import" / "tools"

SHARED_TOOLS = (
    "make_all_furniture.py",
    "make_cad_furniture.py",
    "make_combined_mesh.py",
    "overlay.py",
    "parse_config.json",
    "report.py",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_dual_shell_shared_tools_sha256_parity() -> None:
    for name in SHARED_TOOLS:
        left = STANDALONE_TOOLS / name
        right = HANA_TOOLS / name
        assert left.is_file(), f"standalone/tools 缺少 {name}"
        assert right.is_file(), f"optiflow-plan-import/tools 缺少 {name}"
        assert _sha256(left) == _sha256(right), (
            f"双壳 tools/{name} 已漂移！必须以 standalone/tools/ 为准同步。"
        )


def test_hana_app_ui_js_deduplicated_to_single_source_shim() -> None:
    """Task 5.2：sdk/app-ui.js 为唯一真相源，ui/assets/app-ui.js 只保留轻量转发 shim。"""
    sdk_js = HERE / "optiflow-plan-import" / "sdk" / "app-ui.js"
    ui_js = HERE / "optiflow-plan-import" / "ui" / "assets" / "app-ui.js"
    assert sdk_js.is_file() and sdk_js.stat().st_size > 100_000
    assert ui_js.is_file() and ui_js.stat().st_size < 1024
    text = ui_js.read_text(encoding="utf-8")
    assert "../../sdk/app-ui.js" in text

