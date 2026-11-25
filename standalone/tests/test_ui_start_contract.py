"""界面启动失败路径的静态回归。

没有前端跑测环境，这里只钉住那条曾经让失败任务继续进入 running 的分支：
`if (!r.ok)` 必须 return，且状态必须落成 failed，不能继续读 r.job_id。
"""

from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "ui.html"


def _start_failure_branch() -> str:
    source = UI.read_text(encoding="utf-8")
    start = source.index("$('btn-start').onclick")
    failure = source.index("if (!r.ok) {", start)
    end = source.index("\n    }", failure)
    return source[failure:end + len("\n    }")]


def test_start_failure_returns_and_marks_failed() -> None:
    branch = _start_failure_branch()
    assert "return;" in branch, "提交失败后必须停止，不能继续跑下面的 running 状态"
    assert "RUN.phase = 'failed'" in branch, "失败后界面状态必须是 failed"
    assert "RUN.job = r.job_id" not in branch, "失败分支不能设置 job_id"


def test_start_failure_does_not_fall_through_to_polling() -> None:
    source = UI.read_text(encoding="utf-8")
    start = source.index("$('btn-start').onclick")
    failure = source.index("if (!r.ok) {", start)
    end = source.index("\n    }", failure)
    after = source[end:end + 260]
    assert "pollOnce()" not in after, "失败后不能进入轮询"
