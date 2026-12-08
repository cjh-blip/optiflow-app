# 5 分钟演示 runbook

每条命令都能直接复制粘贴。**行尾 `[未验]` = 今天没有亲自跑过**——我没跑过的步骤不假装跑过，
演示前请自己先跑一遍把它变成已验。

时间按 5 分钟排：0:00 起壳 → 0:40 离线链 → 2:30 MCP → 3:30 真机（未验，可选）→ 4:30 收尾。

## 0:00 起壳（图形入口）

```powershell
python -c "import pathlib; t=pathlib.Path(r'D:\homework\optiflow-app\_启动光枢.bat').read_text('utf-8',errors='replace'); print(chr(10).join(l for l in t.splitlines() if 'PY=' in l or 'REPO=' in l))"
```

今天实跑的输出：

```
set "PY=D:\dev\anaconda3\python.exe"
set "REPO=D:\dev\dialux-compiler"
```

确认这两行指向本机真实路径（`PY` 解释器、`REPO` 解析器仓，后者必须有 `src\main.py`）。
然后**双击** `_启动光枢.bat`，浏览器会开 `http://127.0.0.1:8790/`。那个黑窗口 = 服务，关掉即停。`[未验]`

不开界面时，用探针确认服务活着：

```powershell
curl.exe --noproxy "*" http://127.0.0.1:8790/api/ping
```

> `--noproxy "*"` 不能省：本机系统代理会吃掉 `127.0.0.1` 的请求。`[未验]`

## 0:40 离线链：样图 → 报告正文（**已验**）

```powershell
cd D:\dev\OptiFlow
$env:PYTHONPATH = "src"
python scripts/report_package.py --repo D:\dev\dialux-compiler --out build\report_package
```

今天实跑的输出尾巴（2026-12-08 12:35，退出码 0；长行折行，键值一个不少）：

```
单房间：
【合计】 {'room_count': 1, 'fixture_count': 22, 'area_m2': 97.66, 'total_power_w': 660.0,
          'rooms_compulsory_pass': 0, 'rooms_compulsory_fail': 0, 'rooms_compulsory_unevaluated': 1,
          'rooms_standard_pass': 1, 'rooms_target_met': 0,
          'rooms_unevaluated': {'ugr': 1, 'ra': 1, 'power_density': 1}}
多房间：
【合计】 {'room_count': 2, 'fixture_count': 26, 'area_m2': 195.32, 'total_power_w': 780.0,
          'rooms_compulsory_pass': 0, 'rooms_compulsory_fail': 0, 'rooms_compulsory_unevaluated': 2,
          'rooms_standard_pass': 2, 'rooms_target_met': 0,
          'rooms_unevaluated': {'ugr': 2, 'ra': 2, 'power_density': 2}}
数据包已落盘。
```

紧接着出报告正文（Markdown），一条命令：

```powershell
python -c "import json,pathlib; from optiflow.commands import COMMANDS; pkg=json.loads(pathlib.Path(r'build/report_package/单房间_会议室300.json').read_text(encoding='utf-8')); md=COMMANDS['report.assemble'].handler(package=pkg); pathlib.Path(r'build/report_package/单房间_会议室300.md').write_text(md['markdown'],encoding='utf-8'); print(md['state'])"
```

实跑输出 `{'blocks': 7, 'chars': 1938}`，落盘 4003 字节。打开那个 `.md` 就是报告正文。

再出 DOCX（**已验**，pypandoc 1.17 ＋ 自带 pandoc 3.9）：

```powershell
python -c "import json,pathlib; from optiflow.commands import COMMANDS; pkg=json.loads(pathlib.Path(r'build/report_package/单房间_会议室300.json').read_text(encoding='utf-8')); md=COMMANDS['report.assemble'].handler(package=pkg); print(COMMANDS['report.render_docx'].handler(markdown=md['markdown'], out=r'build/report_package/单房间_会议室300.docx'))"
```

实跑输出 `{'bytes': 13735, 'docx': ...}`，文件 **13735 字节**。

字节数不能证明它「能看」，所以顺手验了内容：解包 `word/document.xml` 得 24986 字符、
**831 个汉字**、1 张表 8 行、215 个文本 run，XML well-formed，无 `Ã`/`â€` 乱码标记。
一个细节值得提前说：`pypandoc_binary` **自带 pandoc 3.9**，PATH 上那个 `pandoc.exe` 是 2.12——
实际用的是 3.9，别拿 2.12 去解释渲染差异。不同 Word 版本的字形/分页没逐一验收。

## 2:30 机器入口：MCP 工具表（**已验**）

```powershell
cd D:\dev\OptiFlow
$env:PYTHONPATH = "src"
python -m optiflow.mcp --self-check
```

实跑退出码 0：逐条打印命令表，并**明确报出它跳过了什么**——本机这两行是

```
[mcp] 跳过壳侧动作 app_commands：ModuleNotFoundError: No module named 'app_commands'
[mcp] 跳过壳侧动作 app_real：ModuleNotFoundError: No module named 'app_real'
```

这不是故障：在平台仓里跑，壳侧（`dialux.real.*`）本就导不进来，它选择**说出原因**而不是假装没有。
工具表是 `commands.COMMANDS` 的**运行时派生**，不是手抄清单——所以新增命令会自动出现在 `tools/list`。
条数看**壳侧模块能不能被 import**：不能 → 23 条且 stderr 两行 `跳过壳侧动作`；能 → 42 条且没有跳过行。
`python -m optiflow.mcp` 会自己去 import 壳侧模块；裸 `import optiflow.mcp` 不会，恒 23。

## 3:30 真机链：**未验，别随手跑**

```powershell
$env:GUANGSHU_REPO = "D:\dev\dialux-compiler"
python D:\homework\optiflow-app\scripts\real_smoke.py
```

它会在桌面上**真的拉起 DIALux** 并点它（导入 → 落灯 → 计算 → 导出 PDF）。要求：DIALux 已装、
没有别的 DIALux 会话在跑、演示时人在旁边看着。`[未验]`

**跑之前先知道一件事**：这条链的 IES 兜底路线会把 `.ies` 复制进 **DIALux 文件对话框当前所在的目录**
（`dialux-compiler/src/executor/uia/luminaire.ps1:427–441` 的 `Get-DialogFolder`），通常是上次用过的
那个目录，往往就是仓库目录。所以**一次真机跑会在 repo 里留下 `.ies`/`.evo`**——今天就是这么来的。
后果：`build_exe.ps1` 的脏树门会拒绝构建。演示完记得把它们移走再打包。

演示时可以讲、不要按：讲清楚它今天一行都还没在这台机器上跑过，以及跑起来后**第一眼看什么**：

- 每个动作后 `input-job-start` / `input-job-end` 两行；出现 `ok=false, reason=no-evo-match`
  说明窗口标题里没认出工程名，平台在**正确地拒绝**，不是故障；
- 失败或取消时回执里的 `residual`：逐动作列出「DIALux 里可能剩下什么」（未保存的 .evo 修改 /
  残留的文件对话框 / 半截点击的按下态）。**我们不回滚**，只如实说。

## 4:30 收尾一句话

今天验过的：Dxf → IR → 布灯方案 → 报告正文（Markdown ＋ DOCX）、MCP 工具表、灯库（26 条，@verifier 独立复算）、
全套单元测试（757 passed / 11 skipped / 0 failed，@verifier 12:33 独立复跑）。
今天没验的：真机链、选型能力（灯库条数 ≠ 选得对）、DOCX 在不同 Word 版本下的字形与分页。

演示脚本里藏一个没验过的步骤，比不做演示更糟——所以上面每一处 `[未验]` 都写出来了。
