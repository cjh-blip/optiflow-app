@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "HERE=%~dp0"

if defined GUANGSHU_PY (
  if exist "%GUANGSHU_PY%" goto run_env_py
)
if exist "%HERE%runtime\python\python.exe" goto run_runtime_py
if exist "%HERE%GuangshuBackend.exe" goto run_backend_here
if exist "%HERE%backend\GuangshuBackend.exe" goto run_backend_sub

where python >nul 2>nul
if %ERRORLEVEL% EQU 0 goto run_sys_python

where py >nul 2>nul
if %ERRORLEVEL% EQU 0 goto run_sys_py

echo {"ok": false, "code": "python_not_found", "error": "Python or GuangshuBackend.exe not found; set GUANGSHU_PY"} 1>&2
exit /b 1

:run_env_py
"%GUANGSHU_PY%" "%HERE%guangshu_cli.py" %*
exit /b %ERRORLEVEL%

:run_runtime_py
"%HERE%runtime\python\python.exe" "%HERE%guangshu_cli.py" %*
exit /b %ERRORLEVEL%

:run_backend_here
"%HERE%GuangshuBackend.exe" --tool guangshu_cli.py %*
exit /b %ERRORLEVEL%

:run_backend_sub
"%HERE%backend\GuangshuBackend.exe" --tool guangshu_cli.py %*
exit /b %ERRORLEVEL%

:run_sys_python
python "%HERE%guangshu_cli.py" %*
exit /b %ERRORLEVEL%

:run_sys_py
py -3 "%HERE%guangshu_cli.py" %*
exit /b %ERRORLEVEL%
