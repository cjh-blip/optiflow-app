@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "HERE=%~dp0"

if defined GUANGSHU_PY (
  if exist "%GUANGSHU_PY%" (
    "%GUANGSHU_PY%" "%HERE%guangshu_cli.py" %*
    exit /b %ERRORLEVEL%
  )
)

if exist "%HERE%runtime\python\python.exe" (
  "%HERE%runtime\python\python.exe" "%HERE%guangshu_cli.py" %*
  exit /b %ERRORLEVEL%
)

if exist "%HERE%GuangshuBackend.exe" (
  "%HERE%GuangshuBackend.exe" --tool guangshu_cli.py %*
  exit /b %ERRORLEVEL%
)

if exist "%HERE%backend\GuangshuBackend.exe" (
  "%HERE%backend\GuangshuBackend.exe" --tool guangshu_cli.py %*
  exit /b %ERRORLEVEL%
)

where python >nul 2>nul
if %ERRORLEVEL% EQU 0 (
  python "%HERE%guangshu_cli.py" %*
  exit /b %ERRORLEVEL%
)

where py >nul 2>nul
if %ERRORLEVEL% EQU 0 (
  py -3 "%HERE%guangshu_cli.py" %*
  exit /b %ERRORLEVEL%
)

echo {"ok": false, "code": "python_not_found", "error": "Python or GuangshuBackend.exe not found; set GUANGSHU_PY"} 1>&2
exit /b 1
