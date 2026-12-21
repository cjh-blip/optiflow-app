# -*- coding: utf-8 -*-
"""Automated headless showcase capture & video/GIF generator for Guangshu v1.14.0.

Features:
- Fully isolated backend subprocess (GUANGSHU_HOME + core/app/_ap.{BASE,WORK} -> temp dir),
  guaranteeing 0 pollution to standalone/runs/ and standalone/work/.
- Headless Chrome CDP driver with SwiftShader WebGL (--no-proxy-server).
- Captures 4 high-res PNGs (1440x900):
    01_cad_overlay.png
    02_room3d_editor.png
    03_dali_isolux.png
    04_meta_bilingual.png
- Records smooth workflow frame sequence and encodes demo_v114.mp4 (H.264 yuv420p)
  and demo_v114.gif (<= 8 MB / 8,388,608 B, 12-15 fps) via ffmpeg.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
STANDALONE_DIR = REPO_ROOT / "standalone"
DEFAULT_OUT_DIR = REPO_ROOT / "assets" / "showcase"
DEFAULT_CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
DEFAULT_OPTIFLOW = r"D:\dev\OptiFlow"
DEFAULT_REPO = r"D:\dev\dialux-compiler"
MAX_GIF_BYTES = 8 * 1024 * 1024  # 8,388,608 B


def _run_isolated_server(tmp_home_str: str, port: int, optiflow_dir: str, repo_dir: str) -> int:
    """Subprocess entrypoint: patch core/app/_ap.{BASE,WORK} before app.main()."""
    tmp_home = Path(tmp_home_str).resolve()
    work_dir = tmp_home / "work"
    runs_dir = tmp_home / "runs"
    work_dir.mkdir(parents=True, exist_ok=True)
    runs_dir.mkdir(parents=True, exist_ok=True)

    os.environ["GUANGSHU_HOME"] = str(tmp_home)
    os.environ["GUANGSHU_OPTIFLOW"] = optiflow_dir
    os.environ["GUANGSHU_REPO"] = repo_dir
    os.environ["GUANGSHU_PY"] = sys.executable
    os.environ["PYTHONNOUSERSITE"] = "1"

    sys.path.insert(0, str(STANDALONE_DIR))
    import core  # noqa: E402
    import app  # noqa: E402
    import app_http  # noqa: F401, E402
    from app_ctx import _ap  # noqa: E402

    core.BASE = tmp_home
    core.WORK = work_dir
    app.BASE = tmp_home
    app.WORK = work_dir
    _ap.BASE = tmp_home
    _ap.WORK = work_dir

    sys.argv = [
        "app.py",
        "--serve",
        "--no-open",
        "--no-probe",
        "--allow-multi-instance",
        "--port",
        str(port),
    ]
    return int(app.main() or 0)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _http_get_json(url: str, timeout: float = 2.0) -> dict | list:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def _wait_backend(port: int, proc: subprocess.Popen, timeout_s: float = 25.0) -> None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.time() + timeout_s
    url = f"http://127.0.0.1:{port}/api/ping"
    while time.time() < deadline:
        if proc.poll() is not None:
            out, err = proc.communicate(timeout=2)
            raise RuntimeError(f"Backend exited early ({proc.returncode}):\n{out}\n{err}")
        try:
            with opener.open(url, timeout=1.0) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.2)
    raise TimeoutError(f"Backend did not respond on {url} within {timeout_s}s")


def _wait_cdp_ws(cdp_port: int, timeout_s: float = 20.0) -> str:
    deadline = time.time() + timeout_s
    url = f"http://127.0.0.1:{cdp_port}/json/list"
    while time.time() < deadline:
        try:
            targets = _http_get_json(url, timeout=1.0)
            if isinstance(targets, list):
                for t in targets:
                    if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                        return str(t["webSocketDebuggerUrl"])
        except Exception:
            time.sleep(0.2)
    raise TimeoutError(f"Chrome CDP did not expose page target on port {cdp_port}")


class CDPClient:
    """Minimal asyncio Chrome DevTools Protocol client over websockets."""

    def __init__(self, ws_url: str) -> None:
        self.ws_url = ws_url
        self._ws = None
        self._seq = 0
        self._pending: dict[int, asyncio.Future] = {}
        self._events: asyncio.Queue = asyncio.Queue()
        self._reader_task: asyncio.Task | None = None
        self.console_errors: list[str] = []
        self.page_errors: list[str] = []

    async def __aenter__(self) -> "CDPClient":
        import websockets

        self._ws = await websockets.connect(self.ws_url, max_size=64 * 1024 * 1024)
        self._reader_task = asyncio.create_task(self._read_loop())
        await self.call("Page.enable")
        await self.call("Runtime.enable")
        await self.call("DOM.enable")
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._reader_task:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except asyncio.CancelledError:
                pass
        if self._ws:
            await self._ws.close()

    async def _read_loop(self) -> None:
        assert self._ws is not None
        async for raw in self._ws:
            msg = json.loads(raw)
            if "id" in msg:
                fut = self._pending.pop(msg["id"], None)
                if fut and not fut.done():
                    if "error" in msg:
                        fut.set_exception(RuntimeError(f"CDP error: {msg['error']}"))
                    else:
                        fut.set_result(msg.get("result", {}))
            else:
                method = msg.get("method", "")
                params = msg.get("params", {})
                if method == "Runtime.consoleAPICalled" and params.get("type") == "error":
                    args = [str(a.get("value") or a.get("description") or "") for a in params.get("args", [])]
                    self.console_errors.append(" ".join(args))
                elif method == "Runtime.exceptionThrown":
                    det = params.get("exceptionDetails", {})
                    self.page_errors.append(det.get("text", "exception"))
                await self._events.put(msg)

    async def call(self, method: str, params: dict | None = None, timeout: float = 30.0) -> dict:
        assert self._ws is not None
        self._seq += 1
        cid = self._seq
        fut = asyncio.get_running_loop().create_future()
        self._pending[cid] = fut
        await self._ws.send(json.dumps({"id": cid, "method": method, "params": params or {}}))
        return await asyncio.wait_for(fut, timeout=timeout)

    async def eval(self, expr: str, await_promise: bool = True):
        res = await self.call(
            "Runtime.evaluate",
            {
                "expression": expr,
                "returnByValue": True,
                "awaitPromise": await_promise,
            },
        )
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    async def navigate(self, url: str) -> None:
        await self.call("Page.navigate", {"url": url})
        await self.wait_until("document.readyState === 'complete'", timeout=20.0)

    async def wait_until(self, js_cond: str, timeout: float = 25.0, interval: float = 0.15):
        deadline = time.time() + timeout
        last_val = None
        while time.time() < deadline:
            try:
                last_val = await self.eval(f"Boolean({js_cond})", await_promise=False)
                if last_val:
                    return True
            except Exception:
                pass
            await asyncio.sleep(interval)
        raise TimeoutError(f"Condition timed out after {timeout}s: {js_cond} (last={last_val})")

    async def click_selector(self, selector: str) -> None:
        ok = await self.eval(
            f"""(() => {{
                const el = document.querySelector({json.dumps(selector)});
                if (!el) return false;
                el.scrollIntoView({{ block: 'center', inline: 'nearest' }});
                el.click();
                return true;
            }})()""",
            await_promise=False,
        )
        if not ok:
            raise RuntimeError(f"Selector not found: {selector}")

    async def screenshot(self, path: Path) -> None:
        res = await self.call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
        data = base64.b64decode(res["data"])
        path.write_bytes(data)

    async def drag_mouse(self, x0: float, y0: float, x1: float, y1: float, steps: int = 12, frame_cb=None) -> None:
        await self.call("Input.dispatchMouseEvent", {
            "type": "mousePressed", "x": x0, "y": y0, "button": "left", "clickCount": 1
        })
        for i in range(1, steps + 1):
            t = i / steps
            x = x0 + (x1 - x0) * t
            y = y0 + (y1 - y0) * t
            await self.call("Input.dispatchMouseEvent", {
                "type": "mouseMoved", "x": x, "y": y, "button": "left"
            })
            await asyncio.sleep(0.04)
            if frame_cb is not None:
                await frame_cb()
        await self.call("Input.dispatchMouseEvent", {
            "type": "mouseReleased", "x": x1, "y": y1, "button": "left", "clickCount": 1
        })


class FrameRecorder:
    """Captures sequential PNG frames for ffmpeg MP4/GIF synthesis."""

    def __init__(self, cdp: CDPClient, frames_dir: Path) -> None:
        self.cdp = cdp
        self.frames_dir = frames_dir
        self.frames_dir.mkdir(parents=True, exist_ok=True)
        self.count = 0

    async def snap(self, repeat: int = 1) -> None:
        res = await self.cdp.call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
        raw = base64.b64decode(res["data"])
        first_path = self.frames_dir / f"frame_{self.count:05d}.png"
        first_path.write_bytes(raw)
        self.count += 1
        for _ in range(max(0, repeat - 1)):
            p = self.frames_dir / f"frame_{self.count:05d}.png"
            p.write_bytes(raw)
            self.count += 1


def _compose_bilingual_split(zh_path: Path, en_path: Path, out_path: Path, width: int, height: int) -> None:
    """Compose a clean side-by-side bilingual comparison inside 1440x900 with a dedicated header bar."""
    half_w = width // 2
    header_h = 44
    pane_h = height - header_h
    img_zh = Image.open(zh_path).convert("RGB").resize((half_w, pane_h), Image.Resampling.LANCZOS)
    img_en = Image.open(en_path).convert("RGB").resize((half_w, pane_h), Image.Resampling.LANCZOS)

    canvas = Image.new("RGB", (width, height), (24, 27, 33))
    canvas.paste(img_zh, (0, header_h))
    canvas.paste(img_en, (half_w, header_h))

    draw = ImageDraw.Draw(canvas)
    # Header bar background & crisp amber divider
    draw.rectangle([0, 0, width, header_h - 1], fill=(24, 27, 33))
    draw.rectangle([0, header_h - 2, width, header_h - 1], fill=(58, 69, 88))
    draw.rectangle([half_w - 2, 0, half_w + 1, height], fill=(232, 146, 60))

    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)
    except Exception:
        font = ImageFont.load_default()

    draw.text((18, 11), "中文状态 · 元认知 Gate 2 物理诊断与有界自纠偏 (#meta-drawer)", fill=(248, 250, 252), font=font)
    draw.text((half_w + 18, 11), "English Mode · Live Bilingual Switch (#lang-toggle → EN)", fill=(232, 146, 60), font=font)

    canvas.save(out_path, format="PNG", optimize=True)


def _encode_videos(frames_dir: Path, out_dir: Path, fps: int) -> tuple[Path, Path]:
    mp4_path = out_dir / "demo_v114.mp4"
    gif_path = out_dir / "demo_v114.gif"
    pattern = str(frames_dir / "frame_%05d.png")

    # 1) High-definition H.264 MP4 (yuv420p)
    cmd_mp4 = [
        "ffmpeg", "-y",
        "-framerate", str(fps),
        "-i", pattern,
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-crf", "20",
        "-movflags", "+faststart",
        str(mp4_path),
    ]
    p1 = subprocess.run(cmd_mp4, capture_output=True, text=True, check=False)
    if p1.returncode != 0 or not mp4_path.exists():
        raise RuntimeError(f"ffmpeg MP4 failed:\n{p1.stderr[-1500:]}")

    # 2) Optimized GIF <= 8 MB via palettegen + paletteuse
    palette_path = frames_dir / "palette.png"
    attempts = [
        (12, 960, 128),
        (12, 840, 112),
        (12, 760, 96),
        (12, 680, 80),
    ]
    for g_fps, scale_w, max_colors in attempts:
        vf_pal = f"fps={g_fps},scale={scale_w}:-1:flags=lanczos,palettegen=max_colors={max_colors}:stats_mode=diff"
        subprocess.run(
            ["ffmpeg", "-y", "-framerate", str(fps), "-i", pattern, "-vf", vf_pal, str(palette_path)],
            capture_output=True, text=True, check=True,
        )
        vf_use = f"fps={g_fps},scale={scale_w}:-1:flags=lanczos[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"
        subprocess.run(
            ["ffmpeg", "-y", "-framerate", str(fps), "-i", pattern, "-i", str(palette_path), "-lavfi", vf_use, str(gif_path)],
            capture_output=True, text=True, check=True,
        )
        sz = gif_path.stat().st_size
        print(f"[GIF] width={scale_w} colors={max_colors} fps={g_fps} -> {sz:,} B ({sz/1024/1024:.2f} MB)")
        if sz <= MAX_GIF_BYTES:
            return mp4_path, gif_path

    raise RuntimeError(f"GIF exceeded {MAX_GIF_BYTES} B even at lowest preset: {gif_path.stat().st_size}")


async def _drive_and_capture(
    base_url: str,
    cdp_port: int,
    out_dir: Path,
    work_dir: Path,
    width: int,
    height: int,
    fps: int,
    skip_video: bool,
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    ws_url = _wait_cdp_ws(cdp_port)
    frames_dir = work_dir / "frames"
    tmp_shots = work_dir / "tmp_shots"
    tmp_shots.mkdir(parents=True, exist_ok=True)

    async with CDPClient(ws_url) as cdp:
        await cdp.call("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height, "deviceScaleFactor": 1, "mobile": False
        })
        rec = FrameRecorder(cdp, frames_dir)

        async def hold(seconds: float) -> None:
            if skip_video:
                await asyncio.sleep(min(0.4, seconds))
                return
            await rec.snap(repeat=max(1, round(seconds * fps)))

        async def step_snap() -> None:
            if not skip_video:
                await rec.snap(repeat=1)

        # ── Scene 0: Start Page (video intro) ────────────────────────────────
        await cdp.navigate(f"{base_url}/?page=start")
        await cdp.wait_until("document.getElementById('start-demo-208') !== null")
        await asyncio.sleep(0.5)
        await hold(2.5)

        # ── Scene 1: 01_cad_overlay.png ──────────────────────────────────────
        await cdp.click_selector("#nav-drawing")
        await cdp.wait_until("document.getElementById('welcome-demo-208') !== null")
        await hold(0.8)
        await cdp.click_selector("#welcome-demo-208")
        await cdp.wait_until(
            "document.querySelector('#overlay-box svg') !== null && "
            "(document.getElementById('sum-grid')?.textContent || '').includes('97.665') && "
            "document.querySelectorAll('#checks li.ok').length === 7",
            timeout=30.0,
        )
        await cdp.click_selector("#btn-furn-tier-refresh")
        await cdp.wait_until("document.querySelectorAll('#furn-tier-list .furn-tier-row').length > 0", timeout=15.0)
        await cdp.eval("window.scrollTo(0, 0)", await_promise=False)
        await asyncio.sleep(0.4)
        p1 = out_dir / "01_cad_overlay.png"
        await cdp.screenshot(p1)
        print(f"[PNG 1] {p1} ({p1.stat().st_size:,} B)")
        await hold(4.0)

        # Subtle interactive zoom/reset in overlay during video
        if not skip_video:
            await cdp.eval("""(() => {
                const svg = document.querySelector('#overlay-box svg');
                if (svg) svg.style.transform = 'translate(-40px, -20px) scale(1.25)';
            })()""", await_promise=False)
            await hold(1.5)
            await cdp.click_selector("#ov-reset")
            await hold(1.0)

        # ── Scene 2: 02_room3d_editor.png ────────────────────────────────────
        await cdp.click_selector("#nav-room3d")
        await cdp.wait_until(
            "(() => {"
            " const fr = document.getElementById('room3d-frame');"
            " const doc = fr && fr.contentDocument;"
            " const win = fr && fr.contentWindow;"
            " if (!doc || !win || !win.__ROOM3D_DEBUG__) return false;"
            " const area = doc.getElementById('stat-area')?.textContent || '—';"
            " const leg = doc.getElementById('heat-legend');"
            " const syncBtn = doc.getElementById('btn-sync-guangshu');"
            " const cvs = doc.querySelector('#viewport canvas');"
            " return area !== '—' && win.__ROOM3D_DEBUG__.getPresetCount() === 171 && "
            "   leg && leg.offsetWidth > 0 && syncBtn && !syncBtn.classList.contains('hidden') && "
            "   cvs && cvs.width > 100 && cvs.height > 100;"
            "})()",
            timeout=25.0,
        )
        await asyncio.sleep(0.5)
        # Wait for Room3D load toast to fade out cleanly before capturing 02_room3d_editor.png
        await cdp.wait_until(
            "!document.getElementById('room3d-frame')?.contentDocument?.getElementById('toast-bar')?.classList.contains('show')",
            timeout=5.0,
        )
        await asyncio.sleep(0.25)
        # Verify canvas is not black
        non_black = await cdp.eval("""(() => {
            const fr = document.getElementById('room3d-frame');
            const doc = fr.contentDocument;
            const cvs = doc.querySelector('#viewport canvas');
            const gl = cvs.getContext('webgl2') || cvs.getContext('webgl');
            if (!gl) return false;
            const px = new Uint8Array(4);
            gl.readPixels(Math.floor(cvs.width/2), Math.floor(cvs.height/2), 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
            return (px[0] + px[1] + px[2]) > 15;
        })()""", await_promise=False)
        if not non_black:
            raise RuntimeError("Room3D WebGL canvas appears black in SwiftShader")

        p2 = out_dir / "02_room3d_editor.png"
        await cdp.screenshot(p2)
        print(f"[PNG 2] {p2} ({p2.stat().st_size:,} B)")
        await hold(3.5)

        if not skip_video:
            # Smooth orbit drag in Room3D viewport
            rect = await cdp.eval("""(() => {
                const fr = document.getElementById('room3d-frame').getBoundingClientRect();
                return { cx: fr.left + fr.width * 0.5, cy: fr.top + fr.height * 0.5 };
            })()""", await_promise=False)
            await cdp.drag_mouse(rect["cx"] - 80, rect["cy"], rect["cx"] + 140, rect["cy"] - 35, steps=14, frame_cb=step_snap)
            await hold(1.5)
            # Switch preset to L-shaped office for visual variety in video
            await cdp.eval("""(() => {
                const fr = document.getElementById('room3d-frame');
                fr.contentWindow.__ROOM3D_DEBUG__.loadPreset('office_l');
            })()""", await_promise=False)
            await asyncio.sleep(0.5)
            await hold(2.5)
            # Switch back to meeting_8x6 before leaving
            await cdp.eval("""(() => {
                const fr = document.getElementById('room3d-frame');
                fr.contentWindow.__ROOM3D_DEBUG__.loadPreset('meeting_8x6');
            })()""", await_promise=False)
            await asyncio.sleep(0.3)

        # ── Scene 3: 03_dali_isolux.png ──────────────────────────────────────
        await cdp.click_selector("#nav-lighting")
        await cdp.wait_until(
            "document.querySelectorAll('#lamp-list input[data-sku]').length >= 2",
            timeout=20.0,
        )
        await hold(1.2)

        # Check the exact 208 SKUs via UI checkboxes & click #lamp-map
        sku_panel = "opple_ledpanelrc-g-re298-33w-4000-wh-ct"
        sku_linear = "opple_ledtrunking-module-l15-35w-4000-120-dali"
        checked_ok = await cdp.eval(f"""(() => {{
            const s1 = document.querySelector('#lamp-list input[data-sku="{sku_panel}"]');
            const s2 = document.querySelector('#lamp-list input[data-sku="{sku_linear}"]');
            if (!s1 || !s2) return false;
            if (!s1.checked) s1.click();
            if (!s2.checked) s2.click();
            return s1.checked && s2.checked;
        }})()""", await_promise=False)
        if not checked_ok:
            raise RuntimeError("Required 208 SKUs not found in #lamp-list")

        await cdp.click_selector("#lamp-map")
        await cdp.wait_until(
            "!document.getElementById('lamp-plan').hidden && "
            "(document.getElementById('lamp-plan').textContent || '').includes('28')",
            timeout=15.0,
        )
        await hold(1.5)

        # Set target_lx=500, target_u0=0.50 and run evaluate + dimming
        await cdp.eval("""(() => {
            const lx = document.getElementById('dim-target-lx');
            const u0 = document.getElementById('dim-target-u0');
            lx.value = '500';
            lx.dispatchEvent(new Event('input', { bubbles: true }));
            lx.dispatchEvent(new Event('change', { bubbles: true }));
            u0.value = '0.50';
            u0.dispatchEvent(new Event('input', { bubbles: true }));
            u0.dispatchEvent(new Event('change', { bubbles: true }));
        })()""", await_promise=False)

        await cdp.click_selector("#btn-eval-ies")
        await cdp.wait_until(
            "!document.getElementById('photo-result').hidden && "
            "document.getElementById('view-isolux').classList.contains('active') && "
            "document.querySelector('#overlay-box svg') !== null",
            timeout=25.0,
        )
        await hold(2.0)

        await cdp.click_selector("#btn-dim-opt")
        await cdp.wait_until(
            "(() => {"
            " const pr = document.getElementById('photo-result')?.textContent || '';"
            " const pb = document.getElementById('photo-banner')?.textContent || '';"
            " return pr.includes('9.71') && pr.includes('6.11') && pr.includes('37.1') &&"
            "   document.getElementById('btn-banner-before') !== null &&"
            "   document.getElementById('btn-banner-after') !== null &&"
            "   pb.includes('37.1');"
            "})()",
            timeout=25.0,
        )
        if not skip_video:
            await cdp.click_selector("#btn-banner-before")
            await hold(1.5)
            await cdp.click_selector("#btn-banner-after")
            await hold(1.5)

        # Ensure both #photo-result and #photo-banner + full isolux heatmap fit cleanly in 1440x900
        await cdp.eval("""(() => {
            const p2 = document.getElementById('pane-step2');
            if (p2) p2.hidden = true;
            const pc = document.getElementById('panel-compare');
            if (pc) pc.hidden = true;
            document.querySelectorAll('#pane-step3 > .row, #pane-step3 > .step-acts').forEach((el) => { el.dataset.prevDisplay = el.style.display; el.style.display = 'none'; });
            const fig = document.getElementById('ov-fig');
            if (fig) { fig.style.height = '345px'; fig.style.flex = '0 0 auto'; }
            const ov = document.getElementById('overlay-box');
            if (ov) { ov.style.minHeight = '0'; ov.style.height = '100%'; }
            const svg = document.querySelector('#overlay-box svg');
            if (svg) { svg.setAttribute('preserveAspectRatio', 'xMidYMid meet'); }
            window.scrollTo(0, 0);
        })()""", await_promise=False)
        await asyncio.sleep(0.4)
        p3 = out_dir / "03_dali_isolux.png"
        await cdp.screenshot(p3)
        print(f"[PNG 3] {p3} ({p3.stat().st_size:,} B)")
        await hold(2.5)

        # Restore lighting panels & layout
        await cdp.eval("""(() => {
            const p2 = document.getElementById('pane-step2');
            if (p2) p2.hidden = false;
            document.querySelectorAll('#pane-step3 > .row, #pane-step3 > .step-acts').forEach((el) => { el.style.display = el.dataset.prevDisplay || ''; });
            const fig = document.getElementById('ov-fig');
            if (fig) { fig.style.height = ''; fig.style.flex = ''; }
            const ov = document.getElementById('overlay-box');
            if (ov) { ov.style.minHeight = ''; ov.style.height = ''; }
        })()""", await_promise=False)

        # ── Scene 4: 04_meta_bilingual.png ───────────────────────────────────
        # Switch to drawing page so CAD overlay sits cleanly beside #meta-drawer
        await cdp.click_selector("#nav-drawing")
        await asyncio.sleep(0.3)
        await cdp.click_selector("#btn-meta-open")
        await cdp.wait_until("!document.getElementById('meta-drawer').hidden")
        await cdp.click_selector("#meta-tab-g2")
        await cdp.click_selector("#meta-g2-diagnose")
        await cdp.wait_until("(document.getElementById('meta-g2-out')?.textContent || '').trim().length > 10", timeout=15.0)
        await cdp.click_selector("#meta-g2-correct")
        await cdp.wait_until("(document.getElementById('meta-g2-out')?.textContent || '').includes('轮次')", timeout=15.0)
        await hold(2.5)

        # Capture zh drawer state at 1080x1284 (scales 1.5x cleanly to 720x856)
        await cdp.call("Emulation.setDeviceMetricsOverride", {
            "width": 1080, "height": 1284, "deviceScaleFactor": 1, "mobile": False
        })
        await asyncio.sleep(0.3)
        zh_shot = tmp_shots / "meta_zh.png"
        await cdp.screenshot(zh_shot)

        # Close meta drawer, restore 1440x900 for video EN switch, then capture 1080x1284 EN pane
        await cdp.call("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height, "deviceScaleFactor": 1, "mobile": False
        })
        await cdp.click_selector("#meta-close")
        await cdp.click_selector("#lang-toggle")
        await cdp.wait_until("document.documentElement.dataset.lang === 'en'", timeout=10.0)
        await asyncio.sleep(0.3)
        await hold(2.5)

        await cdp.call("Emulation.setDeviceMetricsOverride", {
            "width": 1080, "height": 1284, "deviceScaleFactor": 1, "mobile": False
        })
        await asyncio.sleep(0.3)
        en_shot = tmp_shots / "ui_en.png"
        await cdp.screenshot(en_shot)

        # Restore 1440x900 & zh
        await cdp.call("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height, "deviceScaleFactor": 1, "mobile": False
        })

        p4 = out_dir / "04_meta_bilingual.png"
        _compose_bilingual_split(zh_shot, en_shot, p4, width, height)
        print(f"[PNG 4] {p4} ({p4.stat().st_size:,} B)")

        mp4_path, gif_path = (None, None)
        if not skip_video:
            mp4_path, gif_path = _encode_videos(frames_dir, out_dir, fps=fps)

        return {
            "frames_captured": rec.count,
            "duration_s": round(rec.count / fps, 2) if not skip_video else 0.0,
            "console_errors": cdp.console_errors,
            "page_errors": cdp.page_errors,
            "files": {
                "01_cad_overlay.png": p1.stat().st_size,
                "02_room3d_editor.png": p2.stat().st_size,
                "03_dali_isolux.png": p3.stat().st_size,
                "04_meta_bilingual.png": p4.stat().st_size,
                **({"demo_v114.mp4": mp4_path.stat().st_size} if mp4_path else {}),
                **({"demo_v114.gif": gif_path.stat().st_size} if gif_path else {}),
            },
        }


def run_capture(
    out_dir: Path,
    chrome_exe: str,
    optiflow_dir: str,
    repo_dir: str,
    work_dir: Path | None,
    width: int,
    height: int,
    fps: int,
    skip_video: bool,
) -> dict:
    # Ensure loopback requests bypass system proxies (e.g. 127.0.0.1:7890)
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        os.environ.pop(k, None)

    if work_dir is not None:
        work_dir.mkdir(parents=True, exist_ok=True)
        temp_ctx = None
        wroot = work_dir
    else:
        temp_ctx = tempfile.TemporaryDirectory(prefix="gs_showcase_")
        wroot = Path(temp_ctx.name)

    try:
        tmp_home = wroot / "gs_home"
        chrome_profile = wroot / "chrome_profile"
        chrome_profile.mkdir(parents=True, exist_ok=True)

        app_port = _find_free_port()
        cdp_port = _find_free_port()

        srv_cmd = [
            sys.executable,
            str(Path(__file__).resolve()),
            "--serve-isolated",
            str(tmp_home),
            str(app_port),
        ]
        srv_env = os.environ.copy()
        srv_env["GUANGSHU_HOME"] = str(tmp_home)
        srv_env["GUANGSHU_OPTIFLOW"] = optiflow_dir
        srv_env["GUANGSHU_REPO"] = repo_dir
        srv_env["GUANGSHU_PY"] = sys.executable
        srv_env["PYTHONNOUSERSITE"] = "1"
        srv_proc = subprocess.Popen(
            srv_cmd,
            env=srv_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        chrome_proc = None
        try:
            _wait_backend(app_port, srv_proc)
            print(f"[BACKEND] Isolated server ready on http://127.0.0.1:{app_port} (GUANGSHU_HOME={tmp_home})")

            chrome_cmd = [
                chrome_exe,
                "--headless=new",
                f"--remote-debugging-port={cdp_port}",
                f"--user-data-dir={chrome_profile}",
                f"--window-size={width},{height}",
                "--no-first-run",
                "--no-default-browser-check",
                "--no-proxy-server",
                "--disable-gpu-sandbox",
                "--use-gl=angle",
                "--use-angle=swiftshader",
                "--enable-unsafe-swiftshader",
                "--enable-webgl",
                "--ignore-gpu-blocklist",
                "about:blank",
            ]
            chrome_proc = subprocess.Popen(
                chrome_cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            result = asyncio.run(
                _drive_and_capture(
                    f"http://127.0.0.1:{app_port}",
                    cdp_port,
                    out_dir,
                    wroot,
                    width,
                    height,
                    fps,
                    skip_video,
                )
            )
            return result
        finally:
            if chrome_proc is not None:
                chrome_proc.terminate()
                try:
                    chrome_proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    chrome_proc.kill()
            srv_proc.terminate()
            try:
                srv_proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                srv_proc.kill()
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()


def main() -> int:
    if len(sys.argv) >= 4 and sys.argv[1] == "--serve-isolated":
        return _run_isolated_server(
            sys.argv[2],
            int(sys.argv[3]),
            os.environ.get("GUANGSHU_OPTIFLOW", DEFAULT_OPTIFLOW),
            os.environ.get("GUANGSHU_REPO", DEFAULT_REPO),
        )

    ap = argparse.ArgumentParser(description="Capture Guangshu v1.14.0 showcase PNGs, MP4, and GIF.")
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--chrome", default=DEFAULT_CHROME)
    ap.add_argument("--optiflow-dir", default=DEFAULT_OPTIFLOW)
    ap.add_argument("--repo-dir", default=DEFAULT_REPO)
    ap.add_argument("--work-dir", type=Path, default=None)
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--height", type=int, default=900)
    ap.add_argument("--fps", type=int, default=12)
    ap.add_argument("--skip-video", action="store_true")
    args = ap.parse_args()

    res = run_capture(
        out_dir=args.out_dir.resolve(),
        chrome_exe=args.chrome,
        optiflow_dir=args.optiflow_dir,
        repo_dir=args.repo_dir,
        work_dir=args.work_dir.resolve() if args.work_dir else None,
        width=args.width,
        height=args.height,
        fps=args.fps,
        skip_video=args.skip_video,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
