# 光枢 · 一条命令从源码走到安装包
#
# 用法：powershell -NoProfile -ExecutionPolicy Bypass -File D:\homework\optiflow-app\build_all.ps1
#       加 -SkipZip 可跳过绿色版 zip（只想快速验壳时用）
#
# 它依次做三件事，任何一步失败就停：
#   1. build_exe.ps1       → 编 Rust 壳 + PyInstaller 后端 + 拼装 dist\光枢图纸导入\
#   2. build_installer.ps1 → Inno Setup 打安装包 dist\安装\
#   3. 绿色版 zip           → dist\光枢图纸导入_v<版本>_win64.zip
# 最后汇总所有产物的字节数，并核一遍交付目录是否干净。

param(
    [switch]$SkipZip
)

$ErrorActionPreference = "Stop"

$APP = "D:\homework\optiflow-app"
$DIST = "$APP\dist"
$GREEN = "$DIST\光枢图纸导入"
$SETUPDIR = "$DIST\安装"
$VER_FILE = "$APP\standalone\version.py"   # 单一版本来源（同 build_exe.ps1 / make_exe_delivery.ps1）
$m = Select-String -Path $VER_FILE -Pattern 'VERSION\s*=\s*"([^"]+)"' -ErrorAction Stop
$VERSION = $m.Matches[0].Groups[1].Value

$swAll = [Diagnostics.Stopwatch]::StartNew()

Write-Host "══ 1/3 构建壳 + 后端 ══" -ForegroundColor Cyan
$sw = [Diagnostics.Stopwatch]::StartNew()
& powershell -NoProfile -ExecutionPolicy Bypass -File "$APP\build_exe.ps1"
if ($LASTEXITCODE -ne 0) { throw "build_exe.ps1 失败 exit=$LASTEXITCODE" }
Write-Host ("  └ 用时 {0:N0}s" -f $sw.Elapsed.TotalSeconds) -ForegroundColor DarkGray

Write-Host "══ 2/3 打安装包 ══" -ForegroundColor Cyan
$sw = [Diagnostics.Stopwatch]::StartNew()
& powershell -NoProfile -ExecutionPolicy Bypass -File "$APP\build_installer.ps1"
if ($LASTEXITCODE -ne 0) { throw "build_installer.ps1 失败 exit=$LASTEXITCODE" }
Write-Host ("  └ 用时 {0:N0}s" -f $sw.Elapsed.TotalSeconds) -ForegroundColor DarkGray

$zipBytes = 0
if (-not $SkipZip) {
    Write-Host "══ 3/3 打绿色版 zip ══" -ForegroundColor Cyan
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $zip = "$DIST\光枢图纸导入_v${VERSION}_win64.zip"
    Remove-Item $zip -Force -ErrorAction SilentlyContinue
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::CreateFromDirectory(
        $GREEN, $zip, [System.IO.Compression.CompressionLevel]::Optimal, $true)
    $zipBytes = (Get-Item $zip).Length
    Write-Host ("  └ 用时 {0:N0}s" -f $sw.Elapsed.TotalSeconds) -ForegroundColor DarkGray
} else {
    Write-Host "══ 3/3 跳过绿色版 zip（-SkipZip）══" -ForegroundColor DarkGray
}

# ── 汇总 ──────────────────────────────────────────────────────────────
$swAll.Stop()
$shell = Get-Item "$GREEN\光枢图纸导入.exe"
$setup = Get-ChildItem $SETUPDIR -Filter "*.exe" -ErrorAction SilentlyContinue |
         Sort-Object LastWriteTime -Descending | Select-Object -First 1
$all = Get-ChildItem $GREEN -Recurse -File
$dirSum = ($all | Measure-Object Length -Sum).Sum

Write-Host ""
Write-Host "══ 全部完成 ✓ ══" -ForegroundColor Green
Write-Host ("  版本      : {0}" -f $VERSION)
Write-Host ("  壳 exe    : {0:N0} 字节（{1:N2} MB）" -f $shell.Length, ($shell.Length / 1MB))
Write-Host ("  绿色版目录: {0:N1} MB / {1} 个文件" -f ($dirSum / 1MB), $all.Count)
if ($zipBytes) {
    $delta = $zipBytes - 78025128
    Write-Host ("  绿色版 zip: {0:N0} 字节（{1:N2} MB）｜基线 78,025,128｜差 {2:+#,0;-#,0;0}" `
        -f $zipBytes, ($zipBytes / 1MB), $delta)
}
if ($setup) {
    Write-Host ("  安装包    : {0:N0} 字节（{1:N2} MB）" -f $setup.Length, ($setup.Length / 1MB))
    Write-Host ("              {0}" -f $setup.FullName)
}

# 交付目录清单（硬约束：跑完仍可原样打包）
$expect = @("光枢图纸导入.exe", "backend") | Sort-Object
$actual = @(Get-ChildItem $GREEN | Select-Object -ExpandProperty Name) | Sort-Object
$extra = Compare-Object $expect $actual
if ($extra) {
    Write-Host "  !! 交付目录有预期外条目：" -ForegroundColor Yellow
    $extra | ForEach-Object { Write-Host ("     {0} {1}" -f $_.SideIndicator, $_.InputObject) -ForegroundColor Yellow }
} else {
    Write-Host "  目录清单  : 干净（仅 exe + backend\）" -ForegroundColor Green
}
Write-Host ("  总用时    : {0:N0}s" -f $swAll.Elapsed.TotalSeconds)
