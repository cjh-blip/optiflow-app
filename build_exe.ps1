# 打 exe：光枢（Rust WebView2 壳 + Python 后端）
# 用法：powershell -NoProfile -ExecutionPolicy Bypass -File D:\homework\optiflow-app\build_exe.ps1
# 产物：D:\homework\optiflow-app\dist\光枢\
#         光枢.exe        ← Rust 壳（约 1 MB，双击入口）
#         backend\GuangshuBackend.exe + _internal\   ← Python 后端
# 说明：壳只管起后端/开窗/收尸；后端沿用 PyInstaller --onedir（--onefile 每次调用都要重解包两百多兆，慢到不能用）

param([switch]$AllowDirtySnapshot)   # 默认拒绝脏树构建；显式放行才继续，且 provenance 标 (allowed)

$ErrorActionPreference = "Stop"

# 版本号只有一个来源：standalone/version.py（改版本只改那一行）。
# 2026-12-08 之前版本散在三处（本脚本、交付脚本、/api/ping 里还写死 0.1.0），
# 结果改了一堆代码、版本一个都没动；现在统一正则读。
$VER_FILE = "D:\homework\optiflow-app\standalone\version.py"
$m = Select-String -Path $VER_FILE -Pattern 'VERSION\s*=\s*"([^"]+)"' -ErrorAction Stop
if (-not $m) { throw "读不到版本号：$VER_FILE" }
$VERSION = $m.Matches[0].Groups[1].Value

# 解释器：默认用干净打包环境（3.11.15，只装运行时依赖 + PyInstaller），不再用 anaconda 基座。
# 为什么必须换：anaconda 把整个 ML 栈拖进包（2,298 MB / 18,569 文件 / 203 DLL，v0.5 是 158 MB / 63 DLL）。
# 为什么环境建在 D:\dev 而不是仓库目录：2026-12-08 实测，在 D:\homework 这棵树里 `python -m venv`
# 造出来的环境 import ctypes 一律 1114（ERROR_DLL_INIT_FAILED），PyInstaller 产物也一律 0xC0000142；
# 同一份 v0.5 包复制到 D:\dev 就能正常启动——是路径的问题，不是包的问题。打包环境一律放 D:\dev。
# 可用 GUANGSHU_PY 覆盖（回退 anaconda 时须先在那个环境里装好 ezdxf，否则下面这道闸会拦）。
$PY = if ($env:GUANGSHU_PY) { $env:GUANGSHU_PY } else { "D:\dev\guangshu-packenv\Scripts\python.exe" }
if (-not (Test-Path $PY)) { throw "找不到打包解释器：$PY（用 GUANGSHU_PY 指定）" }
$PYKIND = Split-Path (Split-Path $PY -Parent) -Leaf   # 产物由哪个解释器建决定体积基线

# ezdxf 闸（2026-12-08 加的硬闸，保留）：src/parser/dxf.py:17 是**模块级** import ezdxf，
# 缺它 = 包能开、一导图纸就崩。判据从「用户级目录里有没有 ezdxf」改成「这个解释器能不能 import」——
# 环境里装了就够，用户级不参与（下面 PYTHONNOUSERSITE=1 会把用户级整个屏蔽）。
$env:PYTHONNOUSERSITE = "1"
& $PY -c "import ezdxf" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "打包解释器里 import ezdxf 失败：$PY（包能开、图纸导入必坏，先在环境里装 ezdxf）"
}
$APP   = "D:\homework\optiflow-app"
$SA    = "$APP\standalone"
$SHELL = "$APP\shell"
$REPO  = if ($env:GUANGSHU_REPO) { $env:GUANGSHU_REPO } else { "D:\dev\dialux-compiler" }   # 打包机上的解析器仓库；可用环境变量 GUANGSHU_REPO 覆盖
$BUILD = "$APP\.pyi-build"                                  # 构建目录放工作区内（沙箱外写入受限）
$DIST  = "$APP\dist"
$BENAME = "GuangshuBackend"                                 # 后端构建用 ASCII 名（中文名在 PyInstaller 里会变乱码）
$SHOWN  = "光枢"                                              # 用户看到的目录 / 壳 exe 名

if (-not (Test-Path "$SA\app.py")) { throw "找不到 $SA\app.py" }
if (-not (Test-Path "$REPO\src\main.py")) { throw "找不到解析器 $REPO\src\main.py" }
if (-not (Test-Path "$SHELL\Cargo.toml")) { throw "找不到壳工程 $SHELL\Cargo.toml（界面壳已换到 Rust + WebView2）" }

Write-Host "清理旧产物..." -ForegroundColor Cyan
Remove-Item -LiteralPath "$DIST\$BENAME" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath "$DIST\$SHOWN" -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $DIST | Out-Null

# ── 1. 壳：cargo build --release ────────────────────────────────────────────
Write-Host "编译界面壳（Rust + WebView2）..." -ForegroundColor Cyan
Push-Location $SHELL
try {
    & cargo build --release
    if ($LASTEXITCODE -ne 0) { throw "cargo build 失败 exit=$LASTEXITCODE" }
} finally { Pop-Location }
$SHELL_EXE = "$SHELL\target\release\guangshu-shell.exe"
if (-not (Test-Path $SHELL_EXE)) { throw "壳 exe 没产出：$SHELL_EXE" }
$shellSize = (Get-Item $SHELL_EXE).Length

# ── 2. 后端：PyInstaller --onedir --noconsole ──────────────────────────────
# UI 源与产物一致性闸（0.9 D）：源文件在 standalone\ui_src\，产物 ui.html 是构建结果。
# 只改源不重建，或只改产物不改源，都必须在这里停下，不能把赊账界面打进包。
& $PY "$SA\tools\build_ui.py" --check
if ($LASTEXITCODE -ne 0) { throw "UI 构建/一致性检查失败 exit=$LASTEXITCODE" }

Write-Host "开始打包后端（首次约 2~5 分钟）..." -ForegroundColor Cyan

# 别让打包去扫用户级 site-packages（受限令牌下会 PermissionError）
# 根因：PyInstaller 的 bindepend 直接对 site.getusersitepackages() 做 is_dir()，没有任何保护；
# 而那个目录的 ACL 属于另一个沙箱用户 → 连 stat 都被拒。指向一个不存在的可写路径即可绕开。
$env:PYTHONNOUSERSITE = "1"
# 让 PyInstaller 的 INFO 行实时落盘：stdout 被重定向到文件时 Python 默认块缓冲，
# 于是 20 多分钟里日志一个字都没有，现场看起来和「卡死」一模一样（2026-12-08 踩过）。
$env:PYTHONUNBUFFERED = "1"
$env:PYTHONUSERBASE = "$BUILD\userbase"
$env:PYTHONPATH = ""

# 快照瘦身（批文件2/件4 授权，2026-10-24）：add-data 打包前对两组快照根做词级替换，明文层敏感字样归零。
# 词表 = standalone\work\scrub_words.json（gitignore 存位，不入 commit、不进包）；日志只报计数不报词。
# dc 侧先镜像到 .pyi-build\dc_stage 再 scrub —— dc 仓工作树零改动；镜像每次构建重建，天然覆盖再污染。
$WORDS   = "$SA\work\scrub_words.json"

# ── 平台仓快照同步（2026-10-30 补：之前只做 --add-data 取本地快照，没有任何一步从平台仓重灌）──
# 后果教训：快照停在 10-28 20:55，包里 report.py 搜 cct_mixed_k / _ugr_summary 都是 0 命中——
# 10-28 16:08 那笔缺陷 2/3 修复根本没进包，而所有检查（编译成功、目录干净、体积正常）都是绿的。
# 所以「打包」这个词得先包含重灌，否则打的是赊账快照。
$PLAT = if ($env:GUANGSHU_OPTIFLOW) { $env:GUANGSHU_OPTIFLOW } else { "D:\dev\OptiFlow" }
$SNAP = "$SA\optiflow_repo"
if (-not (Test-Path "$PLAT\src\optiflow")) {
    throw "找不到平台仓 $PLAT\src\optiflow（用环境变量 GUANGSHU_OPTIFLOW 指定）"
}
$EXCL = '\\\.git\\|\\__pycache__\\|\\\.pytest_cache\\|\\\.ruff_cache\\|\\build\\|\\pytest-of-'
function Get-SnapHash([string]$root) {
    Get-ChildItem $root -Recurse -File -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -notmatch $EXCL } |
        ForEach-Object {
            [pscustomobject]@{ Rel = $_.FullName.Substring($root.Length + 1); Hash = (Get-FileHash $_.FullName -Algorithm SHA256).Hash }
        }
}
$snapBefore = Get-SnapHash $SNAP
robocopy $PLAT $SNAP /MIR /XD .git __pycache__ .pytest_cache .ruff_cache build pytest-of-cjh .venv *.egg-info /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "平台仓快照同步失败 robocopy=$LASTEXITCODE" }
$snapAfter = Get-SnapHash $SNAP
$bMap = @{}; foreach ($x in $snapBefore) { $bMap[$x.Rel] = $x.Hash }
$aMap = @{}; foreach ($x in $snapAfter)  { $aMap[$x.Rel] = $x.Hash }
$snapAdded   = @($aMap.Keys | Where-Object { -not $bMap.ContainsKey($_) })
$snapRemoved = @($bMap.Keys | Where-Object { -not $aMap.ContainsKey($_) })
$snapChanged = @($aMap.Keys | Where-Object { $bMap.ContainsKey($_) -and $bMap[$_] -ne $aMap[$_] })
$platCommit = (git -C $PLAT rev-parse --short HEAD 2>$null)
$platDate   = (git -C $PLAT log -1 --format=%cd --date=short 2>$null)

# 工作树脏不脏：不校验的话，`快照同步 ← … @ <commit>` 这行会在包里装着
# 未提交改动时仍然自称那个 commit —— 就是文件头警告的"赊账快照"，只是赊的是
# 工作树而不是旧日期（2026-12-08 实发生过一次：快照含未提交的候选路径链，
# 日志却写 a884c6d）。
# 镜像每次构建都跑（上面 /MIR），所以"快照 = 工作树"是常态不变量；
# 因此把脏文件清单一并打进日志，provenance 才是完整的：
#   干净树  → 快照内容 == HEAD，日志的 commit 可信；
#   脏  树  → 快照内容 == 工作树 ≠ HEAD，日志必须把差异点名列出来。
$platDirty = @(git -C $PLAT status --porcelain 2>$null | Where-Object { $_ -notmatch '^\?\?\s+(\.venv/|uv\.lock)' })
if ($platDirty.Count -gt 0) {
    if (-not $AllowDirtySnapshot) {
        # 拒绝：脏树的快照 = 工作树 ≠ HEAD，provenance 那行就会说假话。
        # 只加注不停手等于没有门 —— 所以这里必须停，出口是显式的 -AllowDirtySnapshot。
        Write-Host "  构建被拒  : 平台仓工作树有未提交改动（快照将不等于 commit）" -ForegroundColor Red
        foreach ($d in $platDirty) { Write-Host "    ! $d" -ForegroundColor Red }
        Write-Host "    先提交或回退；仅本机调试时用 -AllowDirtySnapshot（日志会标 (allowed)）" -ForegroundColor Red
        throw "构建被拒：工作树不干净（$($platDirty.Count) 个文件）"
    }
    Write-Host ("  未提交    : {0} 个文件 —— 已由 -AllowDirtySnapshot 显式放行" -f $platDirty.Count) -ForegroundColor Yellow
    foreach ($d in ($platDirty | Select-Object -First 8)) { Write-Host "    ! $d" -ForegroundColor Yellow }
    if ($platDirty.Count -gt 8) { Write-Host "    ……（只列前 8 条）" -ForegroundColor DarkGray }
}
Write-Host ("  快照同步  ← {0} @ {1} ({2}){3}" -f $PLAT, $platCommit, $platDate,
    $(if ($platDirty.Count -gt 0) { " + $($platDirty.Count) dirty (allowed)" } else { "" })) -ForegroundColor Cyan

# 产物没说清是哪个解释器建的：同一个 commit 用 anaconda 与用 .exe-env 打出来是**两个不同的产物**
# （体积基线与 --hidden-import 覆盖面都不同）。基线一旦漂移，没有这一行就会被读成回归。
$pyVer = try { (& $PY -c "import sys;print(sys.version.split()[0])" 2>$null) } catch { "?" }
Write-Host ("  解释器    : {0}  ({1}, {2})" -f $pyVer, $PYKIND, $PY) -ForegroundColor Cyan
Write-Host "  体积基线  : 首次 anaconda 打包 = 新基线；与 .exe-env 产物的差异不是回归" -ForegroundColor DarkGray
Write-Host ("  变更      : 新增 {0} / 修改 {1} / 删除 {2}（共 {3} 个文件）" -f `
    $snapAdded.Count, $snapChanged.Count, $snapRemoved.Count, $snapAfter.Count) -ForegroundColor Cyan
foreach ($x in ($snapAdded   | Select-Object -First 6)) { Write-Host "    + $x" -ForegroundColor DarkGreen }
foreach ($x in ($snapChanged | Select-Object -First 6)) { Write-Host "    ~ $x" -ForegroundColor DarkYellow }
foreach ($x in ($snapRemoved | Select-Object -First 6)) { Write-Host "    - $x" -ForegroundColor DarkRed }
if ($snapChanged.Count -gt 6 -or $snapAdded.Count -gt 6 -or $snapRemoved.Count -gt 6) {
    Write-Host "    ……（只列前 6 条）" -ForegroundColor DarkGray
}

# ── 快照内清理（2026-12-08 coordinator 批准）：只删派生目录，印数再印字节。
# 范围就写在这里，不接受参数扩大：$SNAP 下的 .venv、任意层 __pycache__、src/*.egg-info。
# 三者都能由"跑一次代码"或"再镜像一次"重建，但它们仍是删除，所以必须印出来；
# 且 /XD 只管"以后不拷"，管不了"已经在那儿" —— 这就是为什么需要这一段。
# 另：执行过任何探针的树都会长出新 .pyc，所以清理得放在每次构建里，不能只做一次。
$snapAbs  = (Resolve-Path -LiteralPath $SNAP).Path
$buildAbs = (Resolve-Path -LiteralPath $APP).Path
if (-not $snapAbs.StartsWith($buildAbs, [StringComparison]::OrdinalIgnoreCase)) {
    throw "拒绝清理：$snapAbs 不在构建目录 $buildAbs 之下"
}
$purge = @()
$purge += @(Get-ChildItem -LiteralPath $snapAbs -Directory -Force -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -eq ".venv" })
$purge += @(Get-ChildItem -LiteralPath $snapAbs -Directory -Recurse -Force -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -eq "__pycache__" })
$purge += @(Get-ChildItem -LiteralPath (Join-Path $snapAbs "src") -Directory -Force -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -like "*.egg-info" })
$purgeFiles = 0; $purgeBytes = 0
foreach ($p in $purge) {
    $fs = @(Get-ChildItem -LiteralPath $p.FullName -Recurse -File -Force -ErrorAction SilentlyContinue)
    $purgeFiles += $fs.Count
    $purgeBytes += [int64](($fs | Measure-Object -Property Length -Sum).Sum)
    Remove-Item -LiteralPath $p.FullName -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host ("  快照清理  : 删除 {0} 个目录 / {1} 个文件 / {2:N1} MB（.venv + __pycache__ + *.egg-info，范围限 $snapAbs）" -f `
    $purge.Count, $purgeFiles, ($purgeBytes / 1MB)) -ForegroundColor Cyan

$DCSTAGE = "$BUILD\dc_stage"
if (-not (Test-Path -LiteralPath $WORDS)) { throw "找不到词表 $WORDS" }
Remove-Item -LiteralPath $DCSTAGE -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path "$DCSTAGE\src", "$DCSTAGE\scripts" | Out-Null
robocopy "$REPO\src" "$DCSTAGE\src" /E /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "dc src 镜像失败 robocopy=$LASTEXITCODE" }
robocopy "$REPO\scripts" "$DCSTAGE\scripts" /E /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "dc scripts 镜像失败 robocopy=$LASTEXITCODE" }
& $PY "$APP\scrub_snapshot.py" --words "$WORDS" --roots "$SA\optiflow_repo" "$DCSTAGE\src" "$DCSTAGE\scripts"
if ($LASTEXITCODE -ne 0) { throw "scrub_snapshot 失败 exit=$LASTEXITCODE" }

& $PY -m PyInstaller --noconfirm --clean --onedir --noconsole `
    --name $BENAME `
    --distpath $DIST --workpath "$BUILD\work" --specpath $BUILD `
    --paths $SA `
    --runtime-hook "$SA\_pyi_runtime_hook.py" `
    --add-data "$SA\ui.html;." `
    --add-data "$SA\ui_v2.html;." `
    --add-data "$SA\guangshu_cli.py;." `
    --add-data "$SA\guangshu.cmd;." `
    --add-data "$SA\room3d;room3d" `
    --add-data "$SA\tools;tools" `
    --add-data "$SA\samples;samples" `
    --add-data "$SA\criteria;criteria" `
    --add-data "$SA\optiflow_repo;optiflow_repo" `
    --add-data "$DCSTAGE\src;parser/src" `
    --add-data "$DCSTAGE\scripts;parser/scripts" `
    --hidden-import ezdxf `
    --hidden-import shapely --hidden-import shapely.geometry --hidden-import shapely.ops `
    --hidden-import pypdf --hidden-import fitz `
    --hidden-import pandas --hidden-import openpyxl --hidden-import jsonschema `
    --hidden-import pydantic `
    --hidden-import PIL --hidden-import PIL.Image --hidden-import PIL.ImageTk --hidden-import PIL.ImageDraw `
    --hidden-import tkinter --hidden-import tkinter.filedialog --hidden-import tkinter.ttk `
    --hidden-import app_tk `
    --hidden-import http.cookies --hidden-import hmac --hidden-import secrets --hidden-import uuid `
    --hidden-import app_agent `
    --exclude-module webview --exclude-module clr_loader --exclude-module pythonnet --exclude-module clr `
    --exclude-module PyQt6 --exclude-module PyQt5 `
    --exclude-module PySide6 --exclude-module PySide2 --exclude-module qtpy `
    --exclude-module matplotlib `
    "$SA\app.py"

if (-not (Test-Path "$DIST\$BENAME\$BENAME.exe")) { throw "打包失败：没看到后端 exe" }

# ── 3. 拼装：壳在外层，后端进 backend\ ─────────────────────────────────────
Write-Host "拼装整包..." -ForegroundColor Cyan
$OUT = "$DIST\$SHOWN"
New-Item -ItemType Directory -Force -Path $OUT | Out-Null

Copy-Item -LiteralPath $SHELL_EXE -Destination "$OUT\$SHOWN.exe" -Force
Move-Item -LiteralPath "$DIST\$BENAME" -Destination "$OUT\backend"
if (-not (Test-Path "$OUT\backend\$BENAME.exe")) { throw "拼装后找不到 backend\$BENAME.exe" }
if (Test-Path -LiteralPath "$SA\guangshu.cmd") {
    Copy-Item -LiteralPath "$SA\guangshu.cmd" -Destination "$OUT\backend\guangshu.cmd" -Force
}

$exe = Get-Item "$OUT\$SHOWN.exe"

# 明文层清理（脱敏批文授权件2）：删包内 _internal 下全部 direct_url.json。
# 它是 PEP 610 安装来源元数据、运行时无人读，但带构建机路径——明文层零容忍，删除成本≈0。
$internal = "$OUT\backend\_internal"
$duHits = @()
if (Test-Path -LiteralPath $internal) {
    $duHits = @(Get-ChildItem -LiteralPath $internal -Recurse -File -Filter "direct_url.json" -ErrorAction SilentlyContinue)
    foreach ($f in $duHits) { Remove-Item -LiteralPath $f.FullName -Force }
}
Write-Host ("  direct_url.json 已清 {0} 个（{1}）" -f $duHits.Count, $internal) -ForegroundColor Cyan

$all = Get-ChildItem $OUT -Recurse -File
$backendSize = ($all | Where-Object { $_.FullName -like "$OUT\backend\*" } | Measure-Object Length -Sum).Sum
Write-Host ""
Write-Host "打包完成 ✓" -ForegroundColor Green
Write-Host ("  版本      : {0}" -f $VERSION)
Write-Host ("  壳 exe    : {0}  ({1:N2} MB)" -f $exe.FullName, ($shellSize / 1MB))
Write-Host ("  后端      : backend\  ({0:N1} MB)" -f ($backendSize / 1MB))
Write-Host ("  整包      : {0:N1} MB / {1} 个文件" -f (($all | Measure-Object Length -Sum).Sum / 1MB), $all.Count)
Write-Host ("  双击入口  : {0}" -f $exe.FullName)

# 交付目录清单校验（硬约束「跑完仍可原样打包」）：只应有 exe + backend\。
# 多出 work\ / Guangshu\ / webview2_profile\ 就说明有东西在往程序目录写。
$expect = @(("{0}.exe" -f $SHOWN), "backend") | Sort-Object
$actual = @(Get-ChildItem $OUT | Select-Object -ExpandProperty Name) | Sort-Object
$extra = Compare-Object $expect $actual
if ($extra) {
    Write-Host ""
    Write-Host "!! 交付目录出现预期外条目（可能在运行时被写脏，发布前先查）：" -ForegroundColor Yellow
    $extra | ForEach-Object { Write-Host ("   {0} {1}" -f $_.SideIndicator, $_.InputObject) -ForegroundColor Yellow }
} else {
    Write-Host "  目录清单  : 干净（仅 exe + backend\）" -ForegroundColor Green
}
