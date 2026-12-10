# baseline standalone/ui.html @ e585398: sha256=0d8d33905f5eda228a3367828f62899a3484d02d09b621ad7744f140ea0379b3, bytes=92436
from __future__ import annotations

import json
import re
import subprocess
import sys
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


def test_dom_ids_match_baseline(tmp_path):
    build_ui(SRC, tmp_path / "ui.html")
    text = (tmp_path / "ui.html").read_text("utf-8-sig")
    ids = set(re.findall(r'\bid="([^"]+)"', text))
    assert ids == set(json.loads(BASELINE_IDS.read_text("utf-8")))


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
