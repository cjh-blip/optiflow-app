# 打安装包：光枢 · 图纸导入（Inno Setup）
# 前置：先跑 build_exe.ps1 产出 dist\光枢图纸导入\（壳 + backend\）
# 用法：powershell -NoProfile -ExecutionPolicy Bypass -File D:\homework\optiflow-app\build_installer.ps1
# 产物：dist\安装\光枢图纸导入_v<版本>_win64_setup.exe
#
# 绿色版并行保留：dist\光枢图纸导入\ 不动，安装包只是另一种交付形态。

$ErrorActionPreference = "Stop"

$APP = "D:\homework\optiflow-app"
$ISS = "$APP\installer\guangshu.iss"
$SRC = "$APP\dist\光枢图纸导入"
$OUT = "$APP\dist\安装"

if (-not (Test-Path "$SRC\光枢图纸导入.exe")) {
    throw "找不到 $SRC\光枢图纸导入.exe —— 先跑 build_exe.ps1"
}
if (-not (Test-Path $ISS)) { throw "找不到 $ISS" }

# 版本单一来源（同 build_exe.ps1）：从 standalone/version.py 读，经 ISCC /D 覆盖 .iss 里的默认值
$VER_FILE = "$APP\standalone\version.py"
$m = Select-String -Path $VER_FILE -Pattern 'VERSION\s*=\s*"([^"]+)"' -ErrorAction Stop
$VERSION = $m.Matches[0].Groups[1].Value

# ISCC 探测：常规安装位置优先；再兜 hana-downloader 的重定向临时目录
# （winget 装 user scope 时，安装目录会被 App 沙箱重定向到 .runtime-tmp 下）
$cands = @(
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "D:\dev\Inno Setup 6\ISCC.exe"
)
$iscc = $cands | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
    $rt = "$env:USERPROFILE\.hanako\app-data\hana-downloader\.runtime-tmp"
    if (Test-Path $rt) {
        $iscc = (Get-ChildItem $rt -Recurse -Depth 6 -Filter "ISCC.exe" -File -ErrorAction SilentlyContinue |
                 Select-Object -First 1).FullName
    }
}
if (-not $iscc) {
    throw "找不到 ISCC.exe。装：winget install --id JRSoftware.InnoSetup -s winget（或用 hana-downloader）"
}

Write-Host "ISCC: $iscc" -ForegroundColor Cyan
Write-Host "开始编译安装包（约 30~60 秒）..." -ForegroundColor Cyan

& $iscc "/Qp" "/DMyAppVersion=$VERSION" $ISS
if ($LASTEXITCODE -ne 0) { throw "ISCC 编译失败 exit=$LASTEXITCODE" }

$setup = Get-ChildItem $OUT -Filter "*.exe" -ErrorAction SilentlyContinue |
         Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $setup) { throw "编译报成功但没看到安装包：$OUT" }

Write-Host ""
Write-Host "安装包完成 ✓" -ForegroundColor Green
Write-Host ("  路径 : {0}" -f $setup.FullName)
Write-Host ("  字节 : {0:N0}（{1:N2} MB）" -f $setup.Length, ($setup.Length / 1MB))
Write-Host "  说明 : 未做代码签名 —— 首次运行 SmartScreen 会提示「未知发布者」"
Write-Host "  备注 : 静默安装 /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR=<目录>"
