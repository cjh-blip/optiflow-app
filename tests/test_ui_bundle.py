# baseline standalone/ui.html @ e585398: sha256=0d8d33905f5eda228a3367828f62899a3484d02d09b621ad7744f140ea0379b3, bytes=92436
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "standalone" / "ui_src"
OUT = ROOT / "standalone" / "ui.html"
BASELINE_IDS = ROOT / "tests" / "fixtures" / "ui_baseline_ids.json"
BASELINE_METRICS = ROOT / "tests" / "fixtures" / "ui_baseline_metrics.json"

sys.path.insert(0, str(ROOT / "standalone" / "tools"))
from build_ui import build_ui  # noqa: E402


def test_sources_exist():
    assert (SRC / "index.html").exists()
    assert (SRC / "app.css").exists()
    assert (SRC / "app.js").exists()


def test_build_is_idempotent(tmp_path):
    build_ui(SRC, tmp_path / "ui.html")
    first = (tmp_path / "ui.html").read_bytes()
    build_ui(SRC, tmp_path / "ui.html")
    assert (tmp_path / "ui.html").read_bytes() == first


def test_baseline_ids_are_preserved(tmp_path):
    """拆分与后续改版只许加 id，不许悄悄删掉既有 id（删了就有 JS 挂空）。
    基线是 0.8.2 拆分时的 73 个 id + 0.9 A 新增的 9 个。"""
    build_ui(SRC, tmp_path / "ui.html")
    text = (tmp_path / "ui.html").read_text("utf-8-sig")
    found = re.findall(r'\bid="([^"]+)"', text)
    ids = set(found)
    baseline = set(json.loads(BASELINE_IDS.read_text("utf-8")))
    missing = baseline - ids
    assert not missing, f"既有 id 被删了：{sorted(missing)}"
    dupes = sorted({i for i in found if found.count(i) > 1})
    assert not dupes, f"id 重复了：{dupes}"


def test_single_style_and_script(tmp_path):
    build_ui(SRC, tmp_path / "ui.html")
    text = (tmp_path / "ui.html").read_text("utf-8-sig")
    assert text.count("<style>") == 1
    assert text.count("</style>") == 1
    assert text.count("<script>") == 1
    assert text.count("</script>") == 1


def test_js_syntax(tmp_path):
    build_ui(SRC, tmp_path / "ui.html")
    text = (tmp_path / "ui.html").read_text("utf-8-sig")
    js = text.split("<script>", 1)[1].split("</script>", 1)[0]
    js_file = tmp_path / "ui.js"
    js_file.write_text(js, encoding="utf-8")
    r = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_committed_bundle_matches_sources(tmp_path):
    generated = tmp_path / "ui.html"
    build_ui(SRC, generated)
    assert OUT.read_bytes() == generated.read_bytes()


EDGE_CANDIDATES = [
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]
PROBE_SCRIPT = Path(
    str(Path.home() / ".gemini/config/skills/headless-ui-probe/scripts/measure_page.py")
)
VIEWPORTS = {"1280x720": (1280, 720), "1366x768": (1366, 768), "1280x880": (1280, 880)}
REGEX_FIELDS = ("vw", "vh", "docSH", "bodySH", "bodyOverflowY", "head", "top", "main", "col", "cards")


def _find_edge() -> Path | None:
    for p in EDGE_CANDIDATES:
        if p.exists():
            return p
    return None


def _assert_close(actual, expected, path=""):
    if isinstance(expected, dict):
        assert isinstance(actual, dict), f"{path}: expected dict"
        for k, v in expected.items():
            assert k in actual, f"{path}.{k}: missing"
            _assert_close(actual[k], v, f"{path}.{k}")
    elif isinstance(expected, list):
        assert isinstance(actual, list) and len(actual) == len(expected), f"{path}: list length"
        for i, (a, e) in enumerate(zip(actual, expected)):
            _assert_close(a, e, f"{path}[{i}]")
    elif isinstance(expected, bool):
        assert actual is expected, f"{path}: {actual!r} != {expected!r}"
    elif isinstance(expected, (int, float)):
        assert abs(actual - expected) <= 1, f"{path}: {actual} != {expected} (±1)"
    else:
        assert actual == expected, f"{path}: {actual!r} != {expected!r}"


def test_three_viewport_layout_baseline():
    edge = _find_edge()
    if edge is None or not PROBE_SCRIPT.exists() or shutil.which("python") is None:
        import pytest

        pytest.skip("headless probe unavailable")
    baseline = json.loads(BASELINE_METRICS.read_text("utf-8"))
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        probed = tmp / "probed.html"
        r = subprocess.run(
            [sys.executable, str(PROBE_SCRIPT), str(OUT), str(probed), ".head,.top,.main,.col,.plan,.overlay,.resbar"],
            capture_output=True,
            text=True,
        )
        assert r.returncode == 0, r.stderr
        for key, (w, h) in VIEWPORTS.items():
            dump = subprocess.run(
                [str(edge), "--headless=new", "--disable-gpu", "--no-sandbox",
                 f"--window-size={w},{h}", "--virtual-time-budget=3000", "--dump-dom", probed.as_uri()],
                capture_output=True,
                text=True,
            )
            assert dump.returncode == 0, dump.stderr
            m = re.search(r"GSMEASURE(\{.*?\})ENDGSM", dump.stdout)
            assert m, f"no GSMEASURE in dump for {key}"
            data = json.loads(m.group(1))
            expected = baseline[key]
            for field in REGEX_FIELDS:
                _assert_close(data[field], expected[field], f"{key}.{field}")
