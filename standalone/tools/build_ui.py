from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SRC = ROOT / "standalone" / "ui_src"
DEFAULT_OUT = ROOT / "standalone" / "ui.html"

CSS_MARK = b"<!--GS_CSS-->"
JS_MARK = b"<!--GS_JS-->"


def _crlf(b: bytes) -> bytes:
    """统一换行为 CRLF：源文件用 LF 编辑，产物仍与编辑器里的 Windows 换行一致。"""
    return b.replace(b"\r\n", b"\n").replace(b"\r", b"\n").replace(b"\n", b"\r\n")


def _collect_js_files(src_dir: Path) -> list[Path]:
    """Return JS source files in deterministic order: app.js entry followed by sorted js/*.js."""
    files = [src_dir / "app.js"]
    js_dir = src_dir / "js"
    if js_dir.is_dir():
        files.extend(sorted(js_dir.glob("*.js"), key=lambda p: p.name))
    return files


def build_ui(src_dir: Path, out_file: Path) -> None:
    """Deterministically assemble ui.html from ui_src sources (bytes-preserving)."""
    index = _crlf((src_dir / "index.html").read_bytes())
    css = _crlf((src_dir / "app.css").read_bytes())
    js_chunks = [_crlf(p.read_bytes()) for p in _collect_js_files(src_dir)]
    js = b"\r\n".join(js_chunks)
    if index.count(CSS_MARK) != 1 or index.count(JS_MARK) != 1:
        raise ValueError("index.html must contain exactly one CSS_MARK and one JS_MARK")
    html = index.replace(CSS_MARK, b"<style>" + css + b"</style>").replace(
        JS_MARK, b"<script>" + js + b"</script>"
    )
    out_file.write_bytes(html)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--src", type=Path, default=DEFAULT_SRC)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args(argv)
    if not args.check:
        build_ui(args.src, args.out)
        print(f"wrote {args.out}")
        return 0
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / "ui.html"
        build_ui(args.src, tmp)
        if tmp.read_bytes() != args.out.read_bytes():
            print(f"drift: {args.out} != build from {args.src}", file=sys.stderr)
            return 1
    print(f"ok: {args.out} matches {args.src}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
