"""光枢 · 独立版（交付形态）

用法：
  python app.py                      # 起本地服务并自动开浏览器（默认 8790）
  python app.py --no-open --port N   # 只起服务
  python app.py --cli --dxf 布局图.dxf --dxf-lum 灯具图.dxf [--pdf 报告.pdf] --out 输出目录
                                     # 纯命令行一条龙（不碰界面）

设计：界面走本地 HTTP，逻辑全在 core.py；**不依赖 Hana**，也**不依赖 Node**。
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def _prescan_env():
    """在 import core **之前**把 --repo/--python 写进环境变量。
    core 在 import 时解析路径，所以顺序不能反。"""
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == "--repo" and i + 1 < len(argv):
            os.environ["GUANGSHU_REPO"] = argv[i + 1]
        elif a == "--python" and i + 1 < len(argv):
            os.environ["GUANGSHU_PY"] = argv[i + 1]
        elif a.startswith("--repo="):
            os.environ["GUANGSHU_REPO"] = a.split("=", 1)[1]
        elif a.startswith("--python="):
            os.environ["GUANGSHU_PY"] = a.split("=", 1)[1]


_prescan_env()
import core  # noqa: E402

WORK = HERE / "work"          # 所有产物落这里（独立版不写别处）


class Handler(BaseHTTPRequestHandler):
    server_version = "guangshu/0.1"

    def log_message(self, fmt, *args):     # 安静点
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        n = int(self.headers.get("content-length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except ValueError:
            return {}

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            page = (HERE / "ui.html").read_bytes()
            self.send_response(200)
            self.send_header("content-type", "text/html; charset=utf-8")
            self.send_header("content-length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            return
        if self.path.startswith("/file/"):                 # 预览产物（SVG / HTML）
            rel = self.path[len("/file/"):].split("?")[0]
            target = (WORK / rel).resolve()
            if WORK.resolve() in target.parents and target.exists():
                data = target.read_bytes()
                self.send_response(200)
                self.send_header("content-type", mimetypes.guess_type(str(target))[0] or "application/octet-stream")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
        self.send_error(404)

    def do_POST(self):
        b = self._body()
        try:
            if self.path == "/api/parse":
                p = core.run_parser(b.get("dxf", ""), b.get("dxf_lum"), WORK / "ir.json", b.get("ceil_h") or 4.0)
                if not p["ok"]:
                    return self._json({"ok": False, "error": p["error"]})
                ir = json.loads(Path(p["ir_path"]).read_text(encoding="utf-8"))
                s = core.summarize(ir)
                s["ir_path"] = p["ir_path"]
                return self._json(s)

            if self.path == "/api/overlay":
                p = core.run_parser(b.get("dxf", ""), b.get("dxf_lum"), WORK / "ir.json", b.get("ceil_h") or 4.0)
                if not p["ok"]:
                    return self._json({"ok": False, "error": p["error"]})
                return self._json(core.make_overlay(b.get("dxf", ""), p["ir_path"], WORK / "overlay.svg", b.get("dxf_lum")))

            if self.path == "/api/inputs":
                p = core.run_parser(b.get("dxf", ""), b.get("dxf_lum"), WORK / "ir.json", b.get("ceil_h") or 4.0)
                if not p["ok"]:
                    return self._json({"ok": False, "error": p["error"]})
                return self._json(core.make_inputs(p["ir_path"], WORK))

            if self.path == "/api/report":
                if not b.get("pdf"):
                    return self._json({"ok": False, "error": "缺少 pdf 路径"}, 400)
                return self._json(core.extract_report(b["pdf"], WORK / "report.html", WORK / "report.json"))

            if self.path == "/api/all":
                if not b.get("dxf"):
                    return self._json({"ok": False, "error": "缺少 dxf 路径"}, 400)
                return self._json(core.run_all(b["dxf"], b.get("dxf_lum"), b.get("pdf"), WORK, b.get("ceil_h") or 4.0))

            self.send_error(404)
        except Exception as e:                                  # 任何异常都回 JSON，不给裸 500
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"}, 500)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--cli", action="store_true")
    ap.add_argument("--dxf")
    ap.add_argument("--dxf-lum")
    ap.add_argument("--pdf")
    ap.add_argument("--out", default=str(WORK))
    ap.add_argument("--ceil-h", type=float, default=core.DEFAULT_CEIL_H)
    ap.add_argument("--repo", help="dialux-compiler 仓库路径（也可用环境变量 GUANGSHU_REPO）")
    ap.add_argument("--python", help="跑解析器用的 Python（也可用环境变量 GUANGSHU_PY）")
    a = ap.parse_args()

    # 再写一次（_prescan_env 已保证 import 前生效；这里箭 argparse 的默认/别名路径也覆盖上）
    if a.repo:
        os.environ["GUANGSHU_REPO"] = a.repo
        core.REPO = Path(a.repo)
    if a.python:
        os.environ["GUANGSHU_PY"] = a.python
        core.PY = a.python

    if a.cli:                                                   # 纯命令行：不碰界面
        if not a.dxf:
            print("--cli 需要 --dxf"); return 2
        r = core.run_all(a.dxf, a.dxf_lum, a.pdf, Path(a.out), a.ceil_h)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        if r.get("ok") and r.get("summary"):
            print("\n" + core.summary_line({**r["summary"], "ok": True}))
        return 0 if r.get("ok") else 1

    WORK.mkdir(parents=True, exist_ok=True)
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    url = f"http://127.0.0.1:{a.port}/"
    print(f"光枢 · 独立版已启动：{url}")
    print(f"产物目录：{WORK}")
    print("（Ctrl+C 结束）")
    if not a.no_open:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
