"""PyInstaller 运行时钩子：在入口脚本之前执行。

为什么需要它：exe 是窗口版（noconsole），没有控制台。一旦在 **import 阶段**就崩
（入口脚本的 __main__ 还没轮到），外面只能看到一句 "Unhandled exception in script"
的英文弹框，而且不留任何文件——排障无从下手。

这个钩子做两件事：
1. 启动时先写一行标记（证明解释器起来了、日志路径可用）；
2. 接管 sys.excepthook，把任何未捕获异常（含 import 期）的完整堆栈写进日志。
"""
import os
import sys
import time
import traceback
from pathlib import Path


def _log_path() -> Path:
    """日志目录：逐个候选试写，谁都写不了就用系统临时目录。
    （不能写死 %LOCALAPPDATA%——那个目录可能被别的身份创建过、正常用户反而写不进。）"""
    import tempfile
    cands = [os.environ.get("LOCALAPPDATA"), os.environ.get("APPDATA"), tempfile.gettempdir()]
    for base in cands:
        if not base:
            continue
        d = Path(base) / "Guangshu"
        try:
            d.mkdir(parents=True, exist_ok=True)
            probe = d / ".write_probe"
            probe.write_text("x", encoding="utf-8")
            probe.unlink()
            return d / "guangshu.log"
        except OSError:
            continue
    import tempfile as _t
    return Path(_t.gettempdir()) / "Guangshu" / "guangshu.log"


def _append(text: str) -> None:
    try:
        p = _log_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(text)
    except Exception:
        pass

try:
    _append(f"\n===== 进程启动 {time.strftime('%Y-%m-%d %H:%M:%S')}  argv={sys.argv[1:]!r}"
            f"  frozen={getattr(sys, 'frozen', False)}  meipass={getattr(sys, '_MEIPASS', '-')}\n")
except Exception:
    pass

_orig_excepthook = sys.excepthook


def _hook(exc_type, exc_value, exc_tb):  # noqa: ANN001
    try:
        _append("!! 未捕获异常：\n" + "".join(traceback.format_exception(exc_type, exc_value, exc_tb)) + "\n")
    except Exception:
        pass
    try:
        _orig_excepthook(exc_type, exc_value, exc_tb)
    except Exception:
        pass


sys.excepthook = _hook
