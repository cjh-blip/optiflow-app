# 打 exe：光枢 · 图纸导入（Rust WebView2 壳 + Python 后端）
# 用法：powershell -NoProfile -ExecutionPolicy Bypass -File D:\homework\optiflow-app\build_exe.ps1
# 产物：D:\homework\optiflow-app\dist\光枢图纸导入\
#         光枢图纸导入.exe        ← Rust 壳（约 1 MB，双击入口）
#         backend\GuangshuBackend.exe + _internal\   ← Python 后端
# 说明：壳只管起后端/开窗/收尸；后端沿用 PyInstaller --onedir（--onefile 每次调用都要重解包两百多兆，慢到不能用）

$ErrorActionPreference = "Stop"

$VERSION = "0.6.0"   # 与交付单/Release 对齐，只用于日志与产物追溯；0.6.0 = 界面壳换到 WebView2

$PY    = "D:\homework\optiflow-app\.exe-env\Scripts\python.exe"   # 精简打包环境（只有必需包，不拖 anaconda 全家桶）
$APP   = "D:\homework\optiflow-app"
$SA    = "$APP\standalone"
$SHELL = "$APP\shell"
$REPO  = if ($env:GUANGSHU_REPO) { $env:GUANGSHU_REPO } else { "D:\dev\dialux-compiler" }   # 打包机上的解析器仓库；可用环境变量 GUANGSHU_REPO 覆盖
$BUILD = "$APP\.pyi-build"                                  # 构建目录放工作区内（沙箱外写入受限）
$DIST  = "$APP\dist"
$BENAME = "GuangshuBackend"                                 # 后端构建用 ASCII 名（中文名在 PyInstaller 里会变乱码）
$SHOWN  = "光枢图纸导入"                                      # 用户看到的目录 / 壳 exe 名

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
Write-Host "开始打包后端（首次约 2~5 分钟）..." -ForegroundColor Cyan

# 别让打包去扫用户级 site-packages（受限令牌下会 PermissionError）
# 根因：PyInstaller 的 bindepend 直接对 site.getusersitepackages() 做 is_dir()，没有任何保护；
# 而那个目录的 ACL 属于另一个沙箱用户 → 连 stat 都被拒。指向一个不存在的可写路径即可绕开。
$env:PYTHONNOUSERSITE = "1"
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
robocopy $PLAT $SNAP /MIR /XD .git __pycache__ .pytest_cache .ruff_cache build pytest-of-cjh /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "平台仓快照同步失败 robocopy=$LASTEXITCODE" }
$snapAfter = Get-SnapHash $SNAP
$bMap = @{}; foreach ($x in $snapBefore) { $bMap[$x.Rel] = $x.Hash }
$aMap = @{}; foreach ($x in $snapAfter)  { $aMap[$x.Rel] = $x.Hash }
$snapAdded   = @($aMap.Keys | Where-Object { -not $bMap.ContainsKey($_) })
$snapRemoved = @($bMap.Keys | Where-Object { -not $aMap.ContainsKey($_) })
$snapChanged = @($aMap.Keys | Where-Object { $bMap.ContainsKey($_) -and $bMap[$_] -ne $aMap[$_] })
$platCommit = (git -C $PLAT rev-parse --short HEAD 2>$null)
$platDate   = (git -C $PLAT log -1 --format=%cd --date=short 2>$null)
Write-Host ("  快照同步  ← {0} @ {1} ({2})" -f $PLAT, $platCommit, $platDate) -ForegroundColor Cyan
Write-Host ("  变更      : 新增 {0} / 修改 {1} / 删除 {2}（共 {3} 个文件）" -f `
    $snapAdded.Count, $snapChanged.Count, $snapRemoved.Count, $snapAfter.Count) -ForegroundColor Cyan
foreach ($x in ($snapAdded   | Select-Object -First 6)) { Write-Host "    + $x" -ForegroundColor DarkGreen }
foreach ($x in ($snapChanged | Select-Object -First 6)) { Write-Host "    ~ $x" -ForegroundColor DarkYellow }
foreach ($x in ($snapRemoved | Select-Object -First 6)) { Write-Host "    - $x" -ForegroundColor DarkRed }
if ($snapChanged.Count -gt 6 -or $snapAdded.Count -gt 6 -or $snapRemoved.Count -gt 6) {
    Write-Host "    ……（只列前 6 条）" -ForegroundColor DarkGray
}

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
