"""真机冒烟：import_stf → place_luminaires → calculate → export_report。

**会真的驱动 DIALux**（经 GUANGSHU_REPO 指向的 dialux-compiler runner），不是离线测试。
运行前请自己确认：DIALux 已经打开目标工程（本脚本不含 launch_dialux），并且你人在旁边。

环境变量（前两个必需）：
    GUANGSHU_REPO   dialux-compiler 检出根（含 src/main.py 或 scripts/），不写死盘符
    GUANGSHU_STF    STF 文件绝对路径（import_stf 用）
    GUANGSHU_IES    IES/LDT 文件绝对路径（place_luminaires 用）
    GUANGSHU_PDF    报告输出（缺省 <repo>/work/smoke_report.pdf）
    GUANGSHU_OPTIFLOW  平台仓根（有它才用得上 live 的 optiflow.uia；否则用壳内快照）

每步打印：耗时、回执、**residual**（本工具不回滚，这是「DIALux 里可能留下什么」）。
失败即停并打印异常携带的 residual——后续步骤不再执行，工程保持半成品状态。

用法：
    python scripts/real_smoke.py --dry --repo D:\\dev\\dialux-compiler   # 只打印计划，绝不碰 DIALux
    python scripts/real_smoke.py --repo <repo> --stf <x.stf> --ies <y.ies>
    # CLI 覆盖环境变量；环境变量（GUANGSHU_REPO/STF/IES/EVO/PDF/OPTIFLOW）作为兜底
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"


def _die(msg: str) -> "None":
    print(f"[失败] {msg}")
    raise SystemExit(2)


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _print_residual(residual) -> None:
    items = list(residual or [])
    print("[残留] " + ("无已知残留" if not items else "；".join(items)))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="真机冒烟：导入→布灯→计算→出报告")
    ap.add_argument("--dry", action="store_true", help="只打印计划，不碰 DIALux")
    ap.add_argument("--repo", help="dialux-compiler 检出根（覆盖 GUANGSHU_REPO）")
    ap.add_argument("--stf", help="STF 文件绝对路径（覆盖 GUANGSHU_STF）")
    ap.add_argument("--ies", help="IES/LDT 文件绝对路径（覆盖 GUANGSHU_IES）")
    ap.add_argument("--evo", help=".evo 工程路径（覆盖 GUANGSHU_EVO；只用于窗口预检）")
    args = ap.parse_args(argv)

    # CLI 覆盖环境变量：方便一次性地指路径，不用改用户的环境。
    repo = (args.repo or _env("GUANGSHU_REPO")).strip()
    if not repo:
        _die("没设 --repo 也没设 GUANGSHU_REPO。它要指向 dialux-compiler 检出"
             "（含 scripts/real_action.py），例如 --repo D:\\dev\\dialux-compiler；"
             "本脚本不写死盘符。")
    os.environ["GUANGSHU_REPO"] = repo        # core 在 import 时解析仓库，先写回再 import
    if not (Path(repo) / "src" / "main.py").exists() and not (Path(repo) / "scripts").is_dir():
        _die(f"repo={repo} 不像 dialux-compiler 检出：既没有 src/main.py 也没有 scripts/")

    stf = (args.stf or _env("GUANGSHU_STF")).strip()
    ies = (args.ies or _env("GUANGSHU_IES")).strip()
    evo_hint = (args.evo or _env("GUANGSHU_EVO")).strip() or None
    pdf = _env("GUANGSHU_PDF") or str(Path(repo) / "work" / "smoke_report.pdf")
    if not args.dry:
        for name, val in (("--stf / GUANGSHU_STF", stf), ("--ies / GUANGSHU_IES", ies)):
            if not val:
                _die(f"{name} 没给——真机冒烟需要真实文件路径；只想看计划请加 --dry")
            if not Path(val).is_file():
                _die(f"{name}={val} 不存在")

    sys.path.insert(0, str(STANDALONE))
    import core                                  # 必须在插平台 src 之前：平台 src 里也有一个 core 包
    # 平台仓根给了就插到最前面：壳内快照 `standalone/optiflow_repo` 没有 uia 包，
    # 只有 live 平台仓才有 `optiflow.uia`（窗口预检要用它）。
    plat = _env("GUANGSHU_OPTIFLOW")
    if plat and (Path(plat) / "src" / "optiflow").is_dir():
        sys.path.insert(0, str(Path(plat) / "src"))
        print(f"[计划] 平台仓（live） = {plat}")
    try:
        core._ensure_optiflow_summary()           # optiflow 可 import（取不到会给人话）
    except Exception as exc:                      # noqa: BLE001
        _die(f"平台仓不可用（optiflow 导不进来）：{exc}")
    import app_real                                # noqa: F401 - import 即完成 dialux.real.* 登记
    from optiflow.commands import COMMANDS

    steps = (
        ("dialux.real.import_stf", {"stf": stf}, "STF 导入建壳并保存 .evo"),
        ("dialux.real.place_luminaires", {"ies": ies}, "IES 导入 + 自动排布 + 保存"),
        ("dialux.real.calculate", {}, "触发计算并等结果就绪"),
        ("dialux.real.export_report", {"pdf": pdf}, "报表打印到 PDF"),
    )
    missing = [cid for cid, _, _ in steps if cid not in COMMANDS]
    if missing:
        _die(f"注册表里没有这些动作：{missing}（app_real 没登记成功？）")

    print(f"[计划] runner repo = {core.REPO}")
    print(f"[计划] PDF 输出    = {pdf}")
    for cid, params, why in steps:
        shown = {k: (v if v else "<未设>") for k, v in params.items()}
        print(f"  - {cid}  {why}")
        print(f"      params={json.dumps(shown, ensure_ascii=False)[:160]}")

    try:
        from optiflow.uia.window import find_dialux_hwnd
        # 只在给了 .evo 时才按工程名缩小范围：拿 STF 的文件名去比窗口标题只会假阴。
        hwnd, reason = find_dialux_hwnd(evo_hint)
        print(f"[预检] find_dialux_hwnd({evo_hint!r}) → ({hwnd}, {reason!r})")
        if not hwnd:
            print("[注意] 没找到 DIALux 主窗口：下面每一步都很可能失败。"
                  "先确认工程已打开；只想看计划就加 --dry。")
    except ModuleNotFoundError as exc:            # noqa: PERF203 - 壳内快照没有 uia
        print(f"[预检] 当前 optiflow 里没有 uia 包（{exc}）：设 GUANGSHU_OPTIFLOW=<平台仓根> "
              f"才验得了窗口；继续。")
    except Exception as exc:                      # noqa: BLE001 - 预检失败不拦，但要说明
        print(f"[预检] 查不到窗口（{type(exc).__name__}: {exc}）；继续。")

    if args.dry:
        print("\n[dry] 到此为止，没有碰 DIALux。")
        return 0

    events = []
    app_real.set_step_sink(lambda ev: events.append(ev))
    code = 0
    for cid, params, why in steps:
        print(f"\n=== {cid} —— {why} ===")
        t0 = time.time()
        try:
            out = COMMANDS[cid].handler(**params)
        except Exception as exc:                  # noqa: BLE001 - 冒烟要把失败原样报出来
            print(f"[失败] {type(exc).__name__}: {exc}")
            _print_residual(getattr(exc, "residual", None))
            print(f"[停] 已花 {time.time() - t0:.1f}s。后续步骤不再执行；不回滚。")
            code = 1
            break
        print(f"[成功] {time.time() - t0:.1f}s")
        print("       " + json.dumps(out, ensure_ascii=False, default=str)[:500])
        _print_residual(out.get("residual"))

    print(f"\n[STEP 流] 共 {len(events)} 条（ok=False 的是如实代价，不是崩溃）：")
    for ev in events:
        print(f"  {ev.get('name')}: ok={ev.get('ok')} {ev.get('detail')}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
