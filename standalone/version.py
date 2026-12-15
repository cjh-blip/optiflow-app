"""光枢 · 单一版本来源。

改版本只改下面这一行；三处会读它：
- `build_exe.ps1` / `make_exe_delivery.ps1`（正则解析，写进产物名与日志）
- `app.py` 的 `/api/ping`（界面右下角/标题显示）
- 交付 zip 的文件名

为什么单独一个文件：2026-12-08 之前版本号散在三个地方（build 脚本一个、交付脚本一个、
`/api/ping` 里还写死 `0.1.0`），结果改了十几次代码、版本一个都没动。
"""
from __future__ import annotations

VERSION = "1.12.2"
