# -*- coding: utf-8 -*-
"""光枢离线使用说明与交付校验套件生成器。

用法：
    python standalone/tools/generate_delivery_kit.py \\
        --version 2.1.0 \\
        --commit <short_sha> \\
        --out-dir dist \\
        --files dist/安装/光枢_v2.1.0_win64_setup.exe dist/光枢_v2.1.0_win64.zip

在 `--out-dir` 下生成：
1. `光枢使用说明.html` —— 零外部依赖离线中文使用说明（暖纸视觉、光学透镜 SVG、CSP、暗色与打印样式）
2. `交付校验.json`   —— 记录产品、版本、构建提交、生成时间及全部交付文件 + 说明书的字节数与 SHA-256
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

MANUAL_FILENAME = "光枢使用说明.html"
MANIFEST_FILENAME = "交付校验.json"
PRODUCT_NAME = "光枢"


def _default_version() -> str:
    ver_file = Path(__file__).resolve().parent.parent / "version.py"
    if ver_file.is_file():
        text = ver_file.read_text(encoding="utf-8")
        match = re.search(r'VERSION\s*=\s*"([^"]+)"', text)
        if match:
            return match.group(1)
    return "0.0.0"


def _default_commit() -> str:
    repo_root = Path(__file__).resolve().parent.parent.parent
    try:
        kwargs: dict[str, Any] = {
            "capture_output": True,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "timeout": 5,
            "check": False,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = 0x08000000
        res = subprocess.run(["git", "-C", str(repo_root), "rev-parse", "--short", "HEAD"], **kwargs)
        sha = res.stdout.strip()
        if res.returncode == 0 and sha:
            return sha
    except Exception:  # noqa: BLE001 - 非 git 目录或无 git 环境时安全回退
        pass
    return "unknown"


def sha256_file(path: Path) -> str:
    """以流式分块计算文件 SHA-256（小写十六进制）。"""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _verify_commands_block(version: str, artifact_names: Sequence[str]) -> str:
    names: list[str] = []
    seen: set[str] = set()
    for name in artifact_names:
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    if not names:
        names = [
            f"光枢_v{version}_win64_setup.exe",
            f"光枢_v{version}_win64.zip",
        ]
    if MANUAL_FILENAME not in seen:
        names.append(MANUAL_FILENAME)
    return "\n".join(f'Get-FileHash "{n}" -Algorithm SHA256' for n in names)


def _delivery_list_html(version: str, artifact_names: Sequence[str]) -> str:
    names: list[str] = []
    seen: set[str] = set()
    for name in artifact_names:
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    if not names:
        names = [
            f"光枢_v{version}_win64_setup.exe",
            f"光枢_v{version}_win64.zip",
        ]
    for extra in (MANUAL_FILENAME, MANIFEST_FILENAME):
        if extra not in seen:
            seen.add(extra)
            names.append(extra)
    return "、".join(f"<code>{html.escape(n)}</code>" for n in names)


def render_manual_html(
    *,
    version: str,
    commit: str,
    artifact_names: Sequence[str] = (),
) -> str:
    """渲染零外部依赖离线 HTML 使用说明。"""
    esc_ver = html.escape(version)
    esc_commit = html.escape(commit)
    esc_verify_cmds = html.escape(_verify_commands_block(version, artifact_names), quote=False)
    delivery_items_html = _delivery_list_html(version, artifact_names)

    return rf"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="guangshu-version" content="{esc_ver}">
<meta name="guangshu-build" content="{esc_commit}">
<title>光枢 {esc_ver} 使用说明</title>
<style>
  :root {{
    color-scheme: light;
    --paper: #F6F4EF;
    --surface: #FFFFFF;
    --panel: #ECE9E1;
    --ink: #1F1E1C;
    --muted: #5C5852;
    --line: #DCD6CA;
    --accent: #C24824;
    --note: #FBF1EB;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--paper); color: var(--ink); font: 16px/1.68 "Microsoft YaHei UI", "Microsoft YaHei", system-ui, sans-serif; }}
  .wrap {{ max-width: 960px; margin: auto; padding-inline: clamp(16px, 4vw, 40px); }}
  header {{ padding-block: 30px; background: #1C1B19; color: #F6F4EF; border-bottom: 3px solid #C24824; }}
  .brand {{ display: flex; gap: clamp(14px, 3vw, 24px); align-items: center; }}
  .brand svg {{ display: block; width: clamp(48px, 9vw, 72px); height: auto; flex: none; }}
  header h1 {{ margin: 0; font-size: clamp(24px, 4.8vw, 38px); letter-spacing: 0.01em; }}
  header p {{ margin: 6px 0 0; color: #E8C5A0; font-size: 15px; }}
  main {{ background: var(--surface); padding-bottom: 24px; }}
  h1, h2, h3 {{ line-height: 1.32; }}
  h2 {{ margin: 0 0 12px; font-size: 24px; }}
  h3 {{ margin: 18px 0 6px; font-size: 17px; }}
  p, ul, ol, dl {{ margin: 8px 0 12px; }}
  ul, ol {{ padding-inline-start: 1.55em; }}
  li + li {{ margin-top: 6px; }}
  section {{ padding-block: 24px; border-bottom: 1px solid var(--line); }}
  nav ul {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; list-style: none; padding: 0; }}
  nav li + li {{ margin: 0; }}
  nav a {{ display: block; height: 100%; border: 1px solid var(--line); border-radius: 8px; padding: 9px 13px; text-decoration: none; background: var(--paper); }}
  nav a:hover {{ border-color: var(--accent); }}
  a {{ color: var(--accent); text-underline-offset: .2em; }}
  :is(h2,h3)[tabindex="-1"]:is(:focus,:focus-visible,:target) {{
    background: var(--note);
    border-radius: 4px;
  }}
  :is(h2,h3)[tabindex="-1"]:is(:focus,:target), :focus-visible {{ outline: 2px solid var(--accent); outline-offset: 3px; }}
  .note {{ padding: 10px 14px; border-inline-start: 3px solid var(--accent); background: var(--note); border-radius: 0 6px 6px 0; }}
  pre {{ margin: 10px 0 14px; padding: 12px 14px; background: #1C1B19; color: #F6F4EF; border-radius: 8px; overflow-x: auto; font: 13.5px/1.55 Consolas, "Cascadia Mono", monospace; }}
  code {{ overflow-wrap: anywhere; font: .9em Consolas, "Cascadia Mono", monospace; background: var(--panel); padding: 1px 5px; border-radius: 4px; }}
  pre code {{ background: none; padding: 0; }}
  dt {{ font-weight: 700; margin-top: 10px; }}
  dd {{ margin: 2px 0 8px; color: var(--muted); }}
  table {{ width: 100%; border-collapse: collapse; margin: 12px 0; font-size: 14.5px; }}
  th, td {{ border: 1px solid var(--line); padding: 8px 10px; text-align: left; vertical-align: top; }}
  th {{ background: var(--panel); }}
  .minor, footer {{ font-size: .92em; color: var(--muted); }}
  footer {{ padding-block: 16px; }}
  @media screen and (prefers-color-scheme: dark) {{
    :root {{
      color-scheme: dark;
      --paper: #161513;
      --surface: #1F1E1B;
      --panel: #2B2925;
      --ink: #F2EFE9;
      --muted: #BDB6AC;
      --line: #3C3833;
      --accent: #EA7A54;
      --note: #32221C;
    }}
  }}
  @media (max-width: 560px) {{
    nav ul {{ grid-template-columns: 1fr; }}
    header, section {{ padding-block: 20px; }}
  }}
  @page {{ size: A4; margin: 13mm 16mm; }}
  @media print {{
    body {{ background: white; font-size: 10.5pt; line-height: 1.5; color: black; }}
    .wrap {{ max-width: none; padding-inline: 0; }}
    header {{ padding: 0 0 5mm; background: white; color: black; border-color: #777; }}
    header p, a {{ color: #333; }}
    .brand svg {{ width: 14mm; print-color-adjust: exact; }}
    pre {{ background: #F4F4F4; color: black; border: 1px solid #CCC; white-space: pre-wrap; }}
    nav ul {{ display: block; columns: 2; }}
    nav a {{ border: 0; padding: 1mm 0; background: none; }}
    .note {{ background: white; border-color: #777; break-inside: avoid; }}
  }}
</style>
</head>
<body>
<header><div class="wrap brand"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256" role="img" aria-label="光枢 Guangshu 光学透镜标志">
  <rect x="12" y="12" width="232" height="232" rx="48" fill="#1C1B19" stroke="#3D3832" stroke-width="5"/>
  <rect x="20" y="20" width="216" height="216" rx="40" fill="none" stroke="#2D2A26" stroke-width="2"/>
  <line x1="36" y1="128" x2="220" y2="128" stroke="#47423B" stroke-width="2.5" stroke-dasharray="6 6"/>
  <line x1="40" y1="84" x2="112" y2="84" stroke="#E8B97E" stroke-width="7" stroke-linecap="round"/>
  <line x1="40" y1="128" x2="108" y2="128" stroke="#F6F4EF" stroke-width="7" stroke-linecap="round"/>
  <line x1="40" y1="172" x2="112" y2="172" stroke="#E8B97E" stroke-width="7" stroke-linecap="round"/>
  <line x1="124" y1="84" x2="196" y2="128" stroke="#DF5B32" stroke-width="7" stroke-linecap="round"/>
  <line x1="126" y1="128" x2="194" y2="128" stroke="#F6F4EF" stroke-width="6" stroke-linecap="round"/>
  <line x1="124" y1="172" x2="196" y2="128" stroke="#DF5B32" stroke-width="7" stroke-linecap="round"/>
  <path d="M118 48 C146 80, 146 176, 118 208 C90 176, 90 80, 118 48 Z"
        fill="#35312C" stroke="#F6F4EF" stroke-width="7" stroke-linejoin="round"/>
  <path d="M112 68 C101 98, 101 158, 112 188"
        fill="none" stroke="#E8B97E" stroke-width="3.5" stroke-linecap="round"/>
  <circle cx="198" cy="128" r="22" fill="#C24824" fill-opacity="0.32"/>
  <circle cx="198" cy="128" r="12" fill="#DF5B32" stroke="#F6F4EF" stroke-width="3.5"/>
</svg><div>
  <h1>光枢使用说明</h1>
  <p>Guangshu / OptiFlow · AI 原生照明设计智能体工作台 · Windows x64 · v{esc_ver}</p>
</div></div></header>

<main class="wrap">
<section>
  <h2 id="start" tabindex="-1">快速上手导航</h2>
  <p><strong>光枢（Guangshu / OptiFlow）</strong>是一套本地优先的建筑与室内照明设计智能体工作台：开箱即用零配置即可完成 CAD <code>.dxf</code> 解析、家具语义匹配、Top-3 选灯推荐、IES 离线等照度热力图、DALI 调光、3D 房间建模与交付报告；同时向外部 AI 代理暴露标准 <strong>MCP Server / JSON CLI / SKILL.md</strong>，所有 AI 修改均经由「待审提案」与服务端人类审批锁审阅确认。</p>
  <nav aria-label="使用说明导航">
    <ul>
      <li><a href="#install">1. 安装、首次启动与数据目录</a></li>
      <li><a href="#workbench">2. AI 原生三栏智能体工作台与 6 大产物画布</a></li>
      <li><a href="#models">3. 6+1 模型预设与离线模式</a></li>
      <li><a href="#ai-native">4. 外部 AI 原生接入（MCP / CLI / Skill）</a></li>
      <li><a href="#security">5. 人类审批锁、409 版本冲突 Diff 与安全边界</a></li>
      <li><a href="#verify">6. 版本信息与交付文件 SHA-256 校验</a></li>
    </ul>
  </nav>
  <p class="note"><strong>快捷键提示：</strong>在工作台内按 <code>Ctrl+K</code> 可随时呼出全局命令面板，快速切换主题、复制动态 MCP 配置、查看 <code>guangshu.cmd</code> 命令或一键跳转经典旧版界面（保留当前会话令牌）。</p>
</section>

<section>
  <h2 id="install" tabindex="-1">1. 安装、首次启动与数据目录</h2>
  <ol>
    <li><strong>安装包部署（推荐）：</strong>双击运行 <code>光枢_v{esc_ver}_win64_setup.exe</code>，默认安装至当前用户目录（<code>%LOCALAPPDATA%\Programs\光枢</code>），无需管理员权限即可完成安装。</li>
    <li><strong>绿色版即开即用：</strong>也可直接解压 <code>光枢_v{esc_ver}_win64.zip</code> 至不含受限权限的本地目录（如 <code>D:\Apps\光枢</code>），双击顶层 <code>光枢.exe</code> 启动。软件内置完整 Python 后端运行环境与离线光学计算栈，无需单独配置虚拟环境或联网拉取依赖。</li>
    <li><strong>零配置开箱与密钥隔离：</strong>首次启动无需填写任何 API Key 即可使用离线确定性智能体流水线；后端服务仅监听本机回环随机端口（<code>127.0.0.1</code>），绝不向外网暴露端口，打包产物中不含任何个人密钥、运行记录或历史记忆。</li>
  </ol>
  <dl>
    <dt>程序目录结构（保持顶层洁净）</dt>
    <dd><code>光枢.exe</code>（Rust WebView2 桌面壳）与 <code>backend\</code>（内含 <code>GuangshuBackend.exe</code>、内置依赖及 <code>backend\guangshu.cmd</code> 命令行入口）。</dd>
    <dt>独立用户数据目录</dt>
    <dd><code>%APPDATA%\Guangshu</code>（或环境变量 <code>GUANGSHU_HOME</code> 指定目录；桌面 WebView2 缓存位于 <code>%LOCALAPPDATA%\Guangshu</code>）—— 存放工程项目索引（<code>agent_projects.json</code>）、各次运行产物（<code>runs\</code>）、上传图纸（<code>work\uploads\</code>）、本地模型配置（<code>ai_config.json</code>）与经验账本（<code>memory\</code>），与程序目录完全分离。</dd>
    <dt>升级与卸载保护</dt>
    <dd>覆盖升级或卸载程序仅清理程序目录，默认<strong>保留</strong>用户数据目录中的既有工程与交付成果。</dd>
  </dl>
</section>

<section>
  <h2 id="workbench" tabindex="-1">2. AI 原生三栏智能体工作台与 6 大产物画布</h2>
  <p>默认启动进入暖纸光学美学三栏智能体工作台：左侧为<strong>工程项目与任务历史栏</strong>，中间为<strong>全窗拖拽对话流、工具步骤条与待审提案审批卡</strong>，右侧为 <strong>6 大实时产物画布</strong>。支持浅色暖纸与暗夜曜石双主题一键切换。</p>
  <table>
    <thead>
      <tr><th>画布视图</th><th>展示内容与核心能力</th><th>数据口径说明</th></tr>
    </thead>
    <tbody>
      <tr><td><strong>1. 2D 核对图</strong></td><td>基于 CAD <code>.dxf</code> 或参数化建房生成的矢量 <code>overlay.svg</code>，核对房间轮廓、门窗、家具与灯位布局。</td><td>确定性几何解析产物，支持缩放拖拽。</td></tr>
      <tr><td><strong>2. 等照度热力图</strong></td><td>内置 IES 光度内核渲染的等照度色阶与 DALI 分组调光对比，支持 C0 朝向校核。</td><td>明确标注<strong>预估轨（<code>predicted_</code>）</strong>，用于方案相对排序。</td></tr>
      <tr><td><strong>3. 3D 房间</strong></td><td>内置零外链 Three.js 离线 3D 房间与 171 款家具编辑器（<code>/room3d/</code>），支持无图纸一句话生成与拖拽纠偏。</td><td>右手系 Z-up（米）坐标，直写标准光枢 IR / STF。</td></tr>
      <tr><td><strong>4. UGR 校核</strong></td><td>展示逐席位 UGR 棒棒糖图与 GB/T 50034-2024 限值参考线（如 <code>UGR ≤ 19</code>）。</td><td>未完成 DIALux 观察点实测时诚实呈现「未布测」空态。</td></tr>
      <tr><td><strong>5. 方案对比</strong></td><td>并排对比多组候选灯型、调光或实测方案的 <code>ΔĒ / ΔU₀ / ΔUGR / ΔLPD / 节能比</code>。</td><td>预估轨与实测轨分轨展示，跨轨混比显式告警。</td></tr>
      <tr><td><strong>6. 交付报告</strong></td><td>汇总空间指标、假设三态审计、What-If 敏感性与单文件离线 HTML 报告预览及交付打包。</td><td>终审规范达标仅认 DIALux 实测轨（<code>measured_</code>）。</td></tr>
    </tbody>
  </table>
  <ul>
    <li><strong>左栏工程项目切换器：</strong>通过顶部的项目下拉框与 <code>+</code> 按钮可创建、切换或重命名独立照明工程（如不同楼层、甲方项目），历史运行任务按项目自动筛选隔离，新建对话自动归属当前工程。</li>
    <li><strong>旧版双向互通：</strong>左侧底栏或 <code>Ctrl+K</code> 可随时切换至经典四步旧版工作台（<code>/?legacy=1</code>），旧版右上角提供悬浮「← 返回 v2.0 智能体」按钮，双端切换均自动保留 WebView2 会话令牌（<code>?t=</code>）。</li>
  </ul>
</section>

<section>
  <h2 id="models" tabindex="-1">3. 6+1 模型预设与离线模式</h2>
  <p>点击工作台「引擎设置」弹出层，即可一键套用 <strong>6+1 大模型预设</strong>（自动填入接口地址、协议类型与推荐模型名），并内建光学照明专业术语表上下文（E<sub>av</sub>、U<sub>0</sub>、LPD、UGR、C0、DALI、R<sub>a</sub>/CRI、CCT、MF、IES、STF、GB/T 50034-2024）：</p>
  <table>
    <thead>
      <tr><th>预设名称</th><th>默认端点 / 接入方式</th><th>适用场景与密钥要求</th></tr>
    </thead>
    <tbody>
      <tr><td><strong>Magpie 本地网关</strong>（<code>magpie</code>）</td><td><code>http://127.0.0.1:3425/v1</code>（默认 <code>group/deepseek</code>）</td><td>本机统一模型路由，自动绕过系统代理直连回环。</td></tr>
      <tr><td><strong>DeepSeek</strong>（<code>deepseek</code>）</td><td><code>https://api.deepseek.com/v1</code>（<code>deepseek-chat</code>）</td><td>中文工程问答与多步规划，需填写 API Key。</td></tr>
      <tr><td><strong>通义千问</strong>（<code>qwen</code>）</td><td><code>https://dashscope.aliyuncs.com/compatible-mode/v1</code>（<code>qwen-plus</code>）</td><td>阿里云百炼 OpenAI 兼容接口，需填写 API Key。</td></tr>
      <tr><td><strong>OpenAI</strong>（<code>openai</code>）</td><td><code>https://api.openai.com/v1</code>（<code>gpt-4o-mini</code>）</td><td>标准 OpenAI Chat 接口，需填写 API Key。</td></tr>
      <tr><td><strong>Gemini</strong>（<code>gemini</code>）</td><td><code>https://generativelanguage.googleapis.com</code>（<code>gemini-helium</code>）</td><td>原生 Gemini Interactions 接口，支持多模态审图。</td></tr>
      <tr><td><strong>Ollama 本地离线</strong>（<code>ollama</code>）</td><td><code>http://127.0.0.1:11434/v1</code>（<code>qwen2.5:14b</code>）</td><td>纯局域网/单机离线大模型，无需云端 API Key。</td></tr>
      <tr><td><strong>自定义端点</strong>（<code>custom</code>）</td><td>任意 OpenAI 兼容 Base URL 与模型名</td><td>对接企业内网或私有推理网关。</td></tr>
    </tbody>
  </table>
  <p class="note"><strong>100% 离线确定性回退：</strong>未配置任何模型或断网时，光枢自动运行内置确定性智能体流水线（图纸解析、家具匹配、Top-3 选灯、IES 热力图、DALI 调光、参数化 3D 房间、<code>.evo</code> 容器快检与交付报告全部离线可用）。API Key 仅保存在本机 <code>ai_config.json</code>，接口响应永远脱敏且绝不回传明文。</p>
</section>

<section>
  <h2 id="ai-native" tabindex="-1">4. 外部 AI 原生接入（MCP Server / JSON CLI / SKILL.md）</h2>
  <p>光枢不仅提供桌面 GUI，还面向 Antigravity、Claude Code、Cursor 等外部 AI 代理提供三层原生接入面：</p>
  <ol>
    <li><strong>MCP Server（动态配置一键复制）：</strong>按 <code>Ctrl+K</code> 打开命令面板或访问「AI 接入」，即可一键复制实时生成的 <code>mcpServers</code> JSON 配置；所有工具目录均由后端 <code>commands.py</code> 实时派生。任意工具调用失败时，MCP 同时返回结构化 <code>{{"ok": false, "error": ...}}</code> 与协议级 <code>isError: true</code>，杜绝外部代理误判成功。</li>
    <li><strong>JSON CLI（<code>backend\guangshu.cmd</code>）：</strong>安装目录或绿色版目录下的 <code>backend\guangshu.cmd</code> 提供机器可读的纯 JSON 命令行入口，方便脚本编排与外部代理直接探测当前工程状态：</li>
  </ol>
  <pre><code>backend\guangshu.cmd describe
backend\guangshu.cmd overview
backend\guangshu.cmd proposals --status pending
backend\guangshu.cmd call service.capabilities
backend\guangshu.cmd call &lt;write_action&gt; --allow-write --params-file params.json
backend\guangshu.cmd run-pipeline --ir room_ir.json --ies fixture.ies --out-dir out
backend\guangshu.cmd mcp --transport stdio</code></pre>
  <ol start="3">
    <li><strong>随仓 <code>SKILL.md</code> 协作规范：</strong>工作台支持直接查阅与外部代理共享的照明工程操作规范、预估/实测口径约束与提案审批流程，让外部代理在调用工具时严格遵守光枢工程纪律。</li>
  </ol>
</section>

<section>
  <h2 id="security" tabindex="-1">5. 人类审批锁、409 版本冲突并排 Diff 与安全边界</h2>
  <ul>
    <li><strong>服务端强制人类审批锁：</strong>桌面页加载时由服务端下发进程级 <code>HttpOnly; SameSite=Strict</code> 会话 Cookie（<code>optiflow_human_session</code>）并注入页面 CSRF 令牌。所有正式方案采用、拒绝、撤销与敏感配置读取均在服务端校验该凭证，绝不信任调用方自填字段。外部 MCP、CLI 与未携带人类凭证的 HTTP 调用仅允许提交待审提案（<code>PROPOSE_ONLY</code>），越权调用返回 <code>401</code>。</li>
    <li><strong>409 版本冲突并排 Diff 与显式覆盖：</strong>每份待审提案均记录创建时的槽位修订号（<code>rN</code>）与内容校验和。若提案创建后正式方案已被其他操作更新，尝试采用旧提案时服务端返回 HTTP <code>409 STALE_CONFLICT</code> 并携带 <code>current_state</code>、<code>proposal_patch</code> 与逐字段 <code>diff_rows</code>；界面自动弹出冲突核对框并排展示「字段 | 当前正式方案 | 待审提案」，必须人工勾选确认框后才解锁「强制覆盖」按钮（携带 <code>force_override: true</code> 与人类凭证）并推进修订号。</li>
    <li><strong>按槽位撤销与运行资产隔离：</strong>支持按 <code>room_id</code> / <code>slot_key</code> 独立撤销已采用提案；每次运行资产均按 <code>run_id</code> 隔离存储并阻断路径穿越，响应强制附带 <code>X-Content-Type-Options: nosniff</code>，内联 SVG 额外施加 <code>Content-Security-Policy: sandbox</code>。</li>
    <li><strong>诚实物理边界声明：</strong>进程内光度预估、等照度图与 DALI 调光均显式标注预估轨（<code>uncalibrated_relative_ranking_only</code>），绝不伪造 DIALux 真机实测数据；无真实 DIALux 复算结果时，终审合规签发会被硬门禁拦截。</li>
  </ul>
</section>

<section>
  <h2 id="verify" tabindex="-1">6. 版本信息与交付文件 SHA-256 校验</h2>
  <p>本安装包暂未购买商业 Windows 代码签名证书。首次运行若出现 Windows SmartScreen「未知发布者」提示，请先在 PowerShell 中核对同目录下 <code>{MANIFEST_FILENAME}</code> 内记录的文件名、字节数与 SHA-256 哈希值完全一致后，再点击「更多信息 → 仍要运行」。</p>
  <pre><code>{esc_verify_cmds}</code></pre>
  <p class="minor">本次交付文件清单：{delivery_items_html}。</p>
</section>

<footer>
  <p>光枢（Guangshu / OptiFlow）· 版本 v{esc_ver} · 构建标识 <code>{esc_commit}</code> · Windows x64 离线使用说明</p>
</footer>
</main>
</body>
</html>
"""


def generate_delivery_kit(
    *,
    version: str,
    commit: str,
    out_dir: Path,
    files: Sequence[Path] = (),
) -> dict[str, Any]:
    """生成 `光枢使用说明.html` 与 `交付校验.json`，返回写入的 manifest 字典。"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    resolved_files: list[Path] = []
    seen_paths: set[Path] = set()
    for raw_path in files:
        p = Path(raw_path)
        if not p.is_file():
            raise FileNotFoundError(f"交付文件不存在：{p}")
        resolved = p.resolve()
        if resolved not in seen_paths:
            seen_paths.add(resolved)
            resolved_files.append(p)

    manual_path = out_dir / MANUAL_FILENAME
    manual_resolved = manual_path.resolve()

    non_manual_names = [
        p.name for p in resolved_files if p.resolve() != manual_resolved
    ]
    manual_html = render_manual_html(
        version=version,
        commit=commit,
        artifact_names=non_manual_names,
    )
    manual_path.write_text(manual_html, encoding="utf-8", newline="\n")

    artifacts: list[dict[str, Any]] = []
    included_manual = False
    for p in resolved_files:
        if p.resolve() == manual_resolved:
            included_manual = True
        artifacts.append(
            {
                "filename": p.name,
                "bytes": p.stat().st_size,
                "sha256": sha256_file(p),
            }
        )
    if not included_manual:
        artifacts.append(
            {
                "filename": manual_path.name,
                "bytes": manual_path.stat().st_size,
                "sha256": sha256_file(manual_path),
            }
        )

    manifest: dict[str, Any] = {
        "product": PRODUCT_NAME,
        "version": version,
        "build_commit": commit,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "artifacts": artifacts,
    }
    manifest_path = out_dir / MANIFEST_FILENAME
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="生成光枢离线使用说明（光枢使用说明.html）与交付校验清单（交付校验.json）",
    )
    parser.add_argument(
        "--version",
        default=_default_version(),
        help="交付版本号（默认读取 standalone/version.py）",
    )
    parser.add_argument(
        "--commit",
        default=_default_commit(),
        help="构建短提交哈希（默认读取 git rev-parse --short HEAD）",
    )
    parser.add_argument(
        "--out-dir",
        required=True,
        type=Path,
        help="输出目录（自动创建）",
    )
    parser.add_argument(
        "--files",
        nargs="*",
        default=[],
        type=Path,
        help="待写入交付校验清单的交付产物路径列表",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    manifest = generate_delivery_kit(
        version=str(args.version).strip(),
        commit=str(args.commit).strip() or "unknown",
        out_dir=args.out_dir,
        files=args.files,
    )
    out_dir = Path(args.out_dir)
    print(
        json.dumps(
            {
                "ok": True,
                "manual": str(out_dir / MANUAL_FILENAME),
                "manifest": str(out_dir / MANIFEST_FILENAME),
                "version": manifest["version"],
                "build_commit": manifest["build_commit"],
                "artifact_count": len(manifest["artifacts"]),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
