from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SRC = ROOT / "standalone" / "ui_src"
DEFAULT_OUT = ROOT / "standalone" / "ui.html"

CSS_MARK = "<!--GS_CSS-->"
JS_MARK = "<!--GS_JS-->"


def build_ui(src_dir: Path, out_file: Path) -> None:
    """Deterministically assemble ui.html from three source files."""
    index = (src_dir / "index.html").read_text(encoding="utf-8")
    css = (src_dir / "app.css").read_text(encoding="utf-8")
    js = (src_dir / "app.js").read_text(encoding="utf-8")
    if index.count(CSS_MARK) != 1 or index.count(JS_MARK) != 1:
        raise ValueError("index.html must contain exactly one CSS_MARK and one JS_MARK")
    html = index.replace(CSS_MARK, "<style>\n" + css + "\n</style>").replace(
        JS_MARK, "<script>\n" + js + "\n</script>"
    )
    out_file.write_text(html, encoding="utf-8", newline="\n")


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
