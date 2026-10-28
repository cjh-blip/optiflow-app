# 打 exe：光枢 · 图纸导入
# 用法：powershell -NoProfile -ExecutionPolicy Bypass -File D:\homework\optiflow-app\build_exe.ps1
# 产物：D:\homework\optiflow-app\dist\光枢图纸导入\   （整个文件夹一起拷走，双击里面的 exe）
# 说明：--onedir 而非 --onefile —— 子任务要多次调用自己，onefile 每次都要重新解包两百多兆，慢到不能用。

$ErrorActionPreference = "Stop"

$VERSION = "0.5.0"   # 与交付单/Release 对齐，只用于日志与产物追溯

$PY    = "D:\homework\optiflow-app\.exe-env\Scripts\python.exe"   # 精简打包环境（只有必需包，不拖 anaconda 全家桶）
$APP   = "D:\homework\optiflow-app"
$SA    = "$APP\standalone"
$REPO  = if ($env:GUANGSHU_REPO) { $env:GUANGSHU_REPO } else { "D:\dev\dialux-compiler" }   # 打包机上的解析器仓库；可用环境变量 GUANGSHU_REPO 覆盖
$BUILD = "$APP\.pyi-build"                                  # 构建目录放工作区内（沙箱外写入受限）
$DIST  = "$APP\dist"
$NAME  = "GuangshuPlanImport"                               # 构建用 ASCII 名（中文名在 PyInstaller 里会变乱码）
$SHOWN = "光枢图纸导入"                                        # 打完后改成这个显示名

if (-not (Test-Path "$SA\app.py")) { throw "找不到 $SA\app.py" }
if (-not (Test-Path "$REPO\src\main.py")) { throw "找不到解析器 $REPO\src\main.py" }

Write-Host "清理旧产物..." -ForegroundColor Cyan
Remove-Item -LiteralPath "$DIST\$NAME" -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $DIST | Out-Null

Write-Host "开始打包（首次约 2~5 分钟）..." -ForegroundColor Cyan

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
    --name $NAME `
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

if (-not (Test-Path "$DIST\$NAME\$NAME.exe")) { throw "打包失败：没看到 exe" }

# 改成中文显示名（用户看到的就这个）。旧目录可能被上一次的运行占着，重试几次再改。
for ($i = 0; $i -lt 5; $i++) {
    if (-not (Test-Path "$DIST\$SHOWN")) { break }
    Remove-Item -LiteralPath "$DIST\$SHOWN" -Recurse -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 500
}
if (Test-Path "$DIST\$SHOWN") {
    Write-Host "!! 旧目录仍被占用，本次保留 ASCII 名：$NAME（不影响使用）" -ForegroundColor Yellow
} else {
    Rename-Item -LiteralPath "$DIST\$NAME" -NewName $SHOWN
    Rename-Item -LiteralPath "$DIST\$SHOWN\$NAME.exe" -NewName "$SHOWN.exe" -ErrorAction SilentlyContinue
}

$exe = Get-Item "$DIST\$SHOWN\$SHOWN.exe" -ErrorAction SilentlyContinue
if (-not $exe) { $exe = Get-Item "$DIST\$NAME\$NAME.exe" }

# 明文层清理（脱敏批文授权件2）：删包内 _internal 下全部 direct_url.json。
# 它是 PEP 610 安装来源元数据、运行时无人读，但带构建机路径——明文层零容忍，删除成本≈0。
$internal = Join-Path $exe.Directory.FullName "_internal"
$duHits = @()
if (Test-Path -LiteralPath $internal) {
    $duHits = @(Get-ChildItem -LiteralPath $internal -Recurse -File -Filter "direct_url.json" -ErrorAction SilentlyContinue)
    foreach ($f in $duHits) { Remove-Item -LiteralPath $f.FullName -Force }
}
Write-Host ("  direct_url.json 已清 {0} 个（{1}）" -f $duHits.Count, $internal) -ForegroundColor Cyan

$all = Get-ChildItem $exe.Directory -Recurse -File
Write-Host ""
Write-Host "打包完成 ✓" -ForegroundColor Green
Write-Host ("  版本  : {0}" -f $VERSION)
Write-Host ("  exe   : {0}" -f $exe.FullName)
Write-Host ("  总大小: {0:N1} MB / {1} 个文件" -f (($all | Measure-Object Length -Sum).Sum / 1MB), $all.Count)
