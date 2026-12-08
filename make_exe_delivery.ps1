# 组装可交付的 exe 包：把 dist 里的程序 + 使用说明打成一个 zip
# 用法：powershell -NoProfile -ExecutionPolicy Bypass -File D:\homework\optiflow-app\make_exe_delivery.ps1
# 产物：D:\homework\optiflow-app\dist\_交付\光枢图纸导入_v0.1_win64.zip

$ErrorActionPreference = "Stop"
$VER_FILE = "D:\homework\optiflow-app\standalone\version.py"   # 单一版本来源（同 build_exe.ps1）
$m = Select-String -Path $VER_FILE -Pattern 'VERSION\s*=\s*"([^"]+)"' -ErrorAction Stop
if (-not $m) { throw "读不到版本号：$VER_FILE" }
$VERSION = $m.Matches[0].Groups[1].Value
$APP   = "D:\homework\optiflow-app"
$SRC   = "$APP\dist\光枢图纸导入"
$HAND  = "$APP\dist\_交付"
$STAGE = "$HAND\光枢图纸导入"
$ZIP   = "$HAND\光枢图纸导入_v${VERSION}_win64.zip"

if (-not (Test-Path "$SRC\光枢图纸导入.exe")) { throw "没找到 exe：$SRC\光枢图纸导入.exe（先跑 build_exe.ps1）" }

# 旧交付 zip 不删：挪到 dist\_归档\交付历史\。交付件是历史凭证，删了就追溯不了
# （2026-12-08：原脚本 Remove-Item $HAND 会把上一次的 zip 一起清掉）。
$ARCH = "$APP\dist\_归档\交付历史"
if (Test-Path $HAND) {
    New-Item -ItemType Directory -Force -Path $ARCH | Out-Null
    Get-ChildItem $HAND -Filter *.zip -File -ErrorAction SilentlyContinue | ForEach-Object {
        Move-Item -LiteralPath $_.FullName -Destination (Join-Path $ARCH $_.Name) -Force
    }
}

# 运行时会在程序旁边产生日志/工作目录/浏览器配置，别打进交付包
foreach ($junk in @("Guangshu", "work", "browser_profile", ".cache")) {
    $jp = Join-Path $SRC $junk
    if (Test-Path $jp) { Remove-Item -LiteralPath $jp -Recurse -Force -ErrorAction SilentlyContinue }
}

Write-Host "清空暂存区..." -ForegroundColor Cyan
Remove-Item -LiteralPath $HAND -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $HAND | Out-Null

Write-Host "拷贝程序（约 140 MB，稍等）..." -ForegroundColor Cyan
Copy-Item -LiteralPath $SRC -Destination $HAND -Recurse -Force          # 整目录拷贝：-LiteralPath 不展开通配符，别用 $SRC\*

if (-not (Test-Path "$STAGE\光枢图纸导入.exe")) { throw "拷贝后没看到 exe：$STAGE\光枢图纸导入.exe" }

Write-Host "放入使用说明..." -ForegroundColor Cyan
Copy-Item -LiteralPath "$APP\exe_使用说明.txt" -Destination "$STAGE\使用说明.txt" -Force

Write-Host "打 zip..." -ForegroundColor Cyan
Compress-Archive -LiteralPath $STAGE -DestinationPath $ZIP -CompressionLevel Optimal -Force

$exeItem = Get-Item "$STAGE\光枢图纸导入.exe"
$all = Get-ChildItem $STAGE -Recurse -File
$zipItem = Get-Item $ZIP
Write-Host ""
Write-Host "完成" -ForegroundColor Green
Write-Host ("  exe      : {0}（{1:N1} MB）" -f $exeItem.FullName, ($exeItem.Length / 1MB))
Write-Host ("  文件夹   : {0:N1} MB / {1} 个文件" -f (($all | Measure-Object Length -Sum).Sum / 1MB), $all.Count)
Write-Host ("  交付 zip : {0}（{1:N1} MB）" -f $zipItem.FullName, ($zipItem.Length / 1MB))
