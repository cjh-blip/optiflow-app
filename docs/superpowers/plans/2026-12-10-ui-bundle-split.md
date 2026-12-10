# D · ui.html 拆三文件 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 1617 行的 `standalone/ui.html` 拆成可维护的三份源（HTML/CSS/JS），构建时拼回单文件 `ui.html`，运行时、打包链和布局探针零改动。

**Architecture:** 新增 `standalone/ui_src/{index.html,app.css,app.js}` 作为真相源，`standalone/tools/build_ui.py` 用确定性模板拼成 `standalone/ui.html`。测试在 `tests/test_ui_bundle.py` 检查拼接幂等、DOM id 集合一致、CSS 规则与 JS 语法不漂移；`build_exe.ps1` 调构建脚本但不改变 PyInstaller `--add-data`。

**Tech Stack:** Python 3.11 标准库（pathlib/re）、PowerShell、pytest、Node `--check`、Edge/Chrome headless `--dump-dom`（可选复核）。

**Spec:** `%USERPROFILE%\.gemini\antigravity\brain\9c72eb57-d6ae-49d5-8c70-84119735b3f5\0.9_design_proposal.md` §5。

## Global Constraints

- 输出 `standalone/ui.html` 必须是确定性的：`build_ui.py` 连续跑两次字节完全相同。
- 拆分前后 DOM id 集合严格相等；`<style>` / `<script>` 数目各 1；`node --check` 必须过。
- 构建产物首屏布局逐字段与拆分前相同（1280×720 / 1366×768 / 1280×880，±1px 取整差）。
- 运行时入口不改：后端仍读 `HERE / "ui.html"`，PyInstaller 仍 `--add-data "$SA\ui.html;."`。
- 不引入任何前端框架/依赖；不新增 CSS 颜色、字号、圆角。
- 本子项目只做结构拆分，不改视觉、不改交互、不 bump 版本。
- commit message 前缀 `[wip]` / `[fix]` / `[feat]` / `[chore]`，按用户版本纪律。

## Review Focus

- **直接双击 `file://ui.html`**：必须仍是单文件，不依赖 `/ui.css` `/ui.js`（探针和零后端改动的前提）。
- **源码与产物漂移**：有人只改 `ui_src/app.css` 忘了重建，或只改 `ui.html` 忘了回写源——必须由测试拦住。
- **嵌套 `<style>`/`<script>` 字面量**：JS 字符串里若含 `</script>`，拼接后会提前闭合；拆源时必须核验计数并保留原顺序。
- **CRLF/BOM**：`ui.html` 现为 CRLF 且首字节是 UTF-8 BOM；拼接后不能造成浏览器编码误判或 git 全文件 diff。
- **构建顺序**：`build_exe.ps1` 忘调 `build_ui.py` 会打赊账产物；脚本必须在 PyInstaller 之前调用且失败即停。
- **测试误判**：单看文件存在不等于内容一致；必须比对拼接字节和 DOM id 双向差集。

---

### Task 1: 基线快照与失败测试

**Files:**
- Create: `tests/test_ui_bundle.py`
- Create: `tests/fixtures/ui_baseline_ids.json`（基线 id 清单，从当前 `ui.html` 生成）
- Create: `standalone/tools/build_ui.py`（此任务只建最小骨架，函数未实现）

**Interfaces:**
- Consumes: `standalone/ui.html:1-1617` 当前基线
- Produces: `build_ui(src_dir: Path, out_file: Path) -> None`；`read_bundle(out_file: Path) -> str`；`split_source(out_file: Path, src_dir: Path) -> None`（初始可 raise NotImplementedError）

- [ ] **Step 1: 冻结基线** 
  
  `git rev-parse HEAD` 与 `standalone/ui.html` 的 SHA256/字节数记入测试文件顶部注释；基线 id 集合写入 `tests/fixtures/ui_baseline_ids.json`。

- [ ] **Step 2: 写失败测试** 
  
  ```python
  def test_sources_exist():
      assert Path("standalone/ui_src/index.html").exists()
      assert Path("standalone/ui_src/app.css").exists()
      assert Path("standalone/ui_src/app.js").exists()

  def test_build_is_idempotent(tmp_path):
      build_ui(SRC, tmp_path / "ui.html")
      first = (tmp_path / "ui.html").read_bytes()
      build_ui(SRC, tmp_path / "ui.html")
      assert (tmp_path / "ui.html").read_bytes() == first

  def test_dom_ids_match_baseline(tmp_path):
      build_ui(SRC, tmp_path / "ui.html")
      ids = set(re.findall(r'\bid="([^"]+)"', (tmp_path / "ui.html").read_text("utf-8-sig")))
      assert ids == set(json.loads(BASELINE_IDS.read_text("utf-8")))
  ```

  加 CSS 规则数 / `node --check` / script/style 计数测试各一条。

- [ ] **Step 3: 跑测试确认失败** 
  
  Run: `D:\dev\guangshu-packenv\Scripts\python.exe -m pytest tests/test_ui_bundle.py -v`
  Expected: FAIL，原因 `standalone/ui_src/*` 不存在。

- [ ] **Step 4: 提交失败测试骨架** 
  
  `git add tests/test_ui_bundle.py tests/fixtures/ui_baseline_ids.json standalone/tools/build_ui.py && git commit -m "[wip] D: ui 拆分测试骨架（应失败）"`

---

### Task 2: 生成器与三份源

**Files:**
- Create: `standalone/ui_src/index.html`
- Create: `standalone/ui_src/app.css`
- Create: `standalone/ui_src/app.js`
- Modify: `standalone/tools/build_ui.py`

**Interfaces:**
- Consumes: 当前 `standalone/ui.html` 的 `<style>…</style>` / `<script>…</script>` 内容
- Produces: 三份源文件；`build_ui()` 从此任务起可用

- [ ] **Step 1: 机械拆分** 
  
  用脚本读 `ui.html`，按边界（`<style>`/`</style>`/`<script>`/`</script>`）分别写入三份源。CSS/JS 原文逐字节保留，HTML 骨架去掉 style/script 块并留占位标记 `<!--GS_CSS-->` / `<!--GS_JS-->`。

- [ ] **Step 2: 实现 `build_ui()`** 
  
  签名 `build_ui(src_dir: Path, out_file: Path) -> None`。读三源，用 `index.html.replace("<!--GS_CSS-->", "<style>\n" + css + "\n</style>")` 同样方式注入 JS，写盘。输出换行统一为 `\n` 或保留 CRLF（由你在 Step 1 决定，但必须与 `ui.html` 基线一致，测试断言）。

- [ ] **Step 3: 跑测试确认通过** 
  
  Run: `D:\dev\guangshu-packenv\Scripts\python.exe -m pytest tests/test_ui_bundle.py -v`
  Expected: PASS（所有断言）。

- [ ] **Step 4: 生成并核对 `ui.html`** 
  
  Run: `D:\dev\guangshu-packenv\Scripts\python.exe standalone/tools/build_ui.py --check`
  Expected: 退出码 0，提示 `ui.html` 与源一致；若不一致，重新生成一次即可。

- [ ] **Step 5: 提交** 
  
  `git add standalone/ui_src standalone/tools/build_ui.py standalone/ui.html tests/test_ui_bundle.py && git commit -m "[feat] D: ui 三文件拆分 + 构建脚本"`

---

### Task 3: 构建链接入

**Files:**
- Modify: `build_exe.ps1:67` 前（PyInstaller 之前）
- Modify: `README.md` / `AGENTS.md`（只加一句入口说明，不改版本/数字）

**Interfaces:**
- Consumes: `build_ui.py --check` 与 `build_ui()` 
- Produces: 构建脚本在打 exe 前自动重建 UI，失败即停

- [ ] **Step 1: 修改 build_exe.ps1** 
  
  在 `# ── 2. 后端：PyInstaller` 块之前插入：
  ```powershell
  & $PY "$APP\standalone\tools\build_ui.py" --check
  if ($LASTEXITCODE -ne 0) { throw "UI 构建/一致性检查失败 exit=$LASTEXITCODE" }
  ```
  这样只要源改了没构建，打包直接失败。

- [ ] **Step 3: 文档说明** 
  
  README 开发说明加一句：改 UI 源在 `standalone/ui_src/`，改完跑 `python standalone/tools/build_ui.py` 生成 `standalone/ui.html`，不要直接编辑产物。AGENTS.md 加一句"编译前自动 check，不能直接改产物"。

- [ ] **Step 4: 文档防漂移检查** 
  
  `git diff --check` && 确认没有新增具体指标和日期承诺。

- [ ] **Step 5: 提交** 
  
  `git add build_exe.ps1 README.md AGENTS.md && git commit -m "[chore] D: 打包前自动校验 UI 源与产物一致"`

---

### Task 4: 三视口布局回归

**Files:**
- Modify: `tests/test_ui_bundle.py`
- Create: `tests/fixtures/ui_baseline_metrics.json`

**Interfaces:**
- Consumes: Task 2 产物 `ui.html`
- Produces: 一张"拆分前后布局逐字段相等"的机器证据

- [ ] **Step 1: 固化基线数字** 
  
  把 2026-12-10 的实测数字写入 `ui_baseline_metrics.json`：1280×720 / 1366×768 / 1280×880 的 `vw/vh/docSH/head/top/main/col/cards` 等字段。

- [ ] **Step 4: 测试用 headless 比对** 
  
  测试内调 `measure_page.py` 生成探针页、Edge headless `--dump-dom`，解析 `GSMEASURE{...}ENDGSM`，逐字段与基线比对（±1px）。若 Edge 不在固定路径，跳过并提示，但不失败。

- [ ] **Step 5: 验证** 
  
  Run: `D:\dev\guangshu-packenv\Scripts\python.exe -m pytest tests/test_ui_bundle.py -v`
  Expected: PASS；headless 段若执行则输出三视口数据。

- [  ] **Step 6: 提交** 
  
  `git add tests/test_ui_bundle.py tests/fixtures/ui_baseline_metrics.json && git commit -m "[chore] D: 三视口布局基线回归"`.

---

## Execution Handoff

此计划是 D 子项目的完整实现，四个任务相互依赖但每个都独立可测。按 writing-plans 的要求请你复核：计划保存在 `D:\homework\optiflow-app\docs\superpowers\plans\2026-12-10-ui-bundle-split.md`，是否照此执行？执行方式我可以自己按 native 做，也可以每个任务起一个 subagent + reviewer 做；我建议 native（四个任务小、依赖紧、一次 reviewer 收尾即可）。
