# -*- coding: utf-8 -*-
"""真机 runner 的启动命令：开发态跑仓库脚本，打包态走 exe 自己的 --tool。

背景：``run_real`` 以前在冻结态直接拒跑（"冻结包不带真机链"）。那句判断
来自「包里根本没放 runner」的年代；现在 ``build_exe.ps1`` 已经
``--add-data parser/src;parser/scripts``，再挡就是自己跟自己过不去——
产品 exe 只能跑离线链，真机永远出不了包。

这里钉三件事：
1. 开发态命令指向 ``<repo>/scripts/real_action.py``；
2. 冻结态命令是 ``<exe> --tool parser/scripts/real_action.py …``，参数原样 JSON；
3. 冻结态不再在起进程前就返回"不带真机链"。
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "standalone"))

import core  # noqa: E402


def test_dev_command_uses_repo_script(monkeypatch) -> None:
    monkeypatch.setattr(core, "FROZEN", False)
    monkeypatch.setattr(core, "PY", "python.exe")
    monkeypatch.setattr(core, "REPO", Path(r"D:\dc"))

    cmd = core.real_cmd("import_stf", {"stf": "a.stf"})

    assert cmd[0] == "python.exe"
    assert cmd[1] == str(Path(r"D:\dc") / "scripts" / "real_action.py")
    assert json.loads(cmd[cmd.index("--params-json") + 1]) == {"stf": "a.stf"}


def test_frozen_command_self_dispatches(monkeypatch) -> None:
    monkeypatch.setattr(core, "FROZEN", True)
    monkeypatch.setattr(core, "PY", "GuangshuBackend.exe")

    cmd = core.real_cmd("place_luminaire_at", {"placements": [{"x": 1}]})

    assert cmd[:3] == ["GuangshuBackend.exe", "--tool", "parser/scripts/real_action.py"]
    assert json.loads(cmd[cmd.index("--params-json") + 1]) == {"placements": [{"x": 1}]}


def test_frozen_no_longer_refuses_before_spawning(monkeypatch) -> None:
    class _Proc:
        stdout = iter([])
        stderr = io.StringIO("")
        returncode = 0

        def poll(self):
            return 0

        def wait(self, timeout=None):
            return 0

    seen: dict = {}

    def fake_popen(cmd, **kwargs):
        seen["cmd"] = cmd
        return _Proc()

    monkeypatch.setattr(core, "FROZEN", True)
    monkeypatch.setattr(core, "PY", "GuangshuBackend.exe")
    monkeypatch.setattr(core, "_PY_ERROR", "")
    monkeypatch.setattr(core, "_PY_RESOLVED", True)
    monkeypatch.setattr(core, "child_env", dict)
    monkeypatch.setattr(core.subprocess, "Popen", fake_popen)

    out = core.run_real("import_stf", {"stf": "a.stf"}, timeout=1)

    assert "cmd" in seen, "冻结态不该在起进程前就返回失败"
    assert seen["cmd"][1] == "--tool"
    assert "不带真机链" not in (out.get("err") or "")
    # 没有 receipt 就是失败（如实），但不能是因为"冻结"这个理由
    assert out["ok"] is False and "回执" in out["err"]


# ---------------------------------------------------------------- 可写根
def test_writable_base_survives_broken_tempdir(tmp_path, monkeypatch) -> None:
    """临时目录整体不可用时，不能在建目录之前就崩。

    2026-11-30 真事：受限身份下 ``tempfile.gettempdir()`` 抛 FileNotFoundError，
    冻结包在 import 阶段直接死（core.py:41），连一句人话都没有。
    """
    import tempfile

    def boom():
        raise FileNotFoundError("No usable temporary directory found")

    monkeypatch.setattr(core, "FROZEN", True)
    monkeypatch.setattr(core, "HERE", tmp_path / "meipass")
    monkeypatch.setattr(tempfile, "gettempdir", boom)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.delenv("APPDATA", raising=False)

    base = core._writable_base("光枢测试")

    assert base.is_dir(), "应当退到可写的 LOCALAPPDATA"
    assert str(tmp_path) in str(base)


def test_writable_base_never_raises_when_nothing_writable(tmp_path, monkeypatch) -> None:
    import tempfile

    def boom():
        raise FileNotFoundError("nope")

    def deny(*a, **kw):
        raise PermissionError("denied")

    monkeypatch.setattr(core, "FROZEN", True)
    monkeypatch.setattr(core, "HERE", tmp_path / "meipass")
    monkeypatch.setattr(tempfile, "gettempdir", boom)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setattr(core.Path, "mkdir", deny)     # 所有候选都写不进去

    base = core._writable_base("光枢测试")

    assert isinstance(base, Path), "全都不行也要给个路径，让程序能起来再报错"


# ---------------------------------------------------------------- 可写根
def test_writable_base_survives_broken_tempdir(tmp_path, monkeypatch) -> None:
    """临时目录整体不可用时，不能在建目录之前就崩。

    2026-11-30 真事：受限身份下 ``tempfile.gettempdir()`` 抛 FileNotFoundError，
    冻结包在 import 阶段直接死（core.py:41），连一句人话都没有。
    """
    import tempfile

    def boom():
        raise FileNotFoundError("No usable temporary directory found")

    monkeypatch.setattr(core, "FROZEN", True)
    monkeypatch.setattr(core, "HERE", tmp_path / "meipass")
    monkeypatch.setattr(tempfile, "gettempdir", boom)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.delenv("APPDATA", raising=False)

    base = core._writable_base("光枢测试")

    assert base.is_dir(), "应当退到可写的 LOCALAPPDATA"
    assert str(tmp_path) in str(base)


def test_writable_base_never_raises_when_nothing_writable(tmp_path, monkeypatch) -> None:
    import tempfile

    def boom():
        raise FileNotFoundError("nope")

    def deny(*a, **kw):
        raise PermissionError("denied")

    monkeypatch.setattr(core, "FROZEN", True)
    monkeypatch.setattr(core, "HERE", tmp_path / "meipass")
    monkeypatch.setattr(tempfile, "gettempdir", boom)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setattr(core.Path, "mkdir", deny)     # 所有候选都写不进去

    base = core._writable_base("光枢测试")

    assert isinstance(base, Path), "全都不行也要给个路径，让程序能起来再报错"
