# -*- coding: utf-8 -*-
"""版本号单一来源门禁：version.py / CHANGELOG / app_http / 构建脚本必须一致。

纯文件解析，不启动 HTTP、不 import app.py；用 pathlib 相对仓库根定位，
保证从仓库根跑 `pytest` 时稳定。
"""
from __future__ import annotations

import io
import re
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT / "standalone" / "version.py"
CHANGELOG = ROOT / "CHANGELOG.md"
APP_HTTP = ROOT / "standalone" / "app_http.py"
BUILD_SCRIPTS = (
    ROOT / "build_all.ps1",
    ROOT / "build_exe.ps1",
    ROOT / "build_installer.ps1",
    ROOT / "make_exe_delivery.ps1",
)


def _version_py_value() -> str:
    text = VERSION_FILE.read_text(encoding="utf-8")
    m = re.search(r'VERSION\s*=\s*"([^"]+)"', text)
    assert m, "standalone/version.py 里找不到 VERSION 赋值"
    return m.group(1)


def _changelog_first_version() -> str:
    text = CHANGELOG.read_text(encoding="utf-8")
    m = re.search(r"^## v([0-9]+\.[0-9]+\.[0-9]+)", text, re.MULTILINE)
    assert m, "CHANGELOG.md 里找不到 `## v<版本>` 标题"
    return m.group(1)


def test_version_py_matches_changelog_top_entry() -> None:
    assert _version_py_value() == _changelog_first_version()


def _code_without_comments(text: str) -> str:
    """去掉 # 注释后再判断，避免把 `# v0.13.0 ...` 这类版本说明误判为硬编码。"""
    try:
        tokens = tokenize.generate_tokens(io.StringIO(text).readline)
        return " ".join(t.string for t in tokens if t.type != tokenize.COMMENT)
    except tokenize.TokenError:
        return text


def test_app_http_reads_version_from_single_source() -> None:
    text = APP_HTTP.read_text(encoding="utf-8")
    assert "from version import VERSION as APP_VERSION" in text
    code = _code_without_comments(text)
    assert "0.13.0" not in code, "app_http.py 不应硬编码版本号，必须读 version.py"


def test_build_scripts_reference_version_file() -> None:
    for script in BUILD_SCRIPTS:
        assert script.is_file(), f"缺少构建脚本 {script.name}"
        normalized = script.read_text(encoding="utf-8").replace("\\", "/")
        assert "standalone/version.py" in normalized, f"{script.name} 未引用 standalone/version.py"
