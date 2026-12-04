@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion

title 神牛密钥工坊 · Godox Key Studio v9.1.2
cd /d "%~dp0"

echo ============================================================
echo   神牛密钥工坊 (Godox Key Studio v9.1.2) 一键启动器
echo ============================================================
echo.

set "PY_EXE="
if exist "%~dp0tools\python\python.exe" (
    set "PY_EXE=%~dp0tools\python\python.exe"
) else (
    where python >nul 2>nul
    if !errorlevel! equ 0 (
        set "PY_EXE=python"
    ) else (
        where py >nul 2>nul
        if !errorlevel! equ 0 (
            set "PY_EXE=py -3"
        )
    )
)

if not defined PY_EXE (
    echo [错误] 未检测到 Python 运行环境。
    echo 请确认仓库内 tools\python\python.exe 存在，或安装 Python 3.10+ 后重试。
    echo.
    pause
    exit /b 1
)

set "PORT=18780"
for /l %%P in (18780,1,18799) do (
    netstat -ano -p TCP 2>nul | findstr /R /C:":%%P .*LISTENING" >nul
    if !errorlevel! neq 0 (
        set "PORT=%%P"
        goto :port_ready
    )
)

:port_ready
echo [信息] Python : %PY_EXE%
echo [信息] 监听端口: %PORT%
echo [信息] 启动后将自动在默认浏览器打开 http://127.0.0.1:%PORT%/
echo [提示] 关闭本窗口或按 Ctrl+C 即可停止本地服务。
echo.

%PY_EXE% "%~dp0studio\server.py" --host 127.0.0.1 --port %PORT% --open
set "EXIT_CODE=%errorlevel%"
if %EXIT_CODE% neq 0 (
    echo.
    echo [异常] 服务已退出，错误码: %EXIT_CODE%
    pause
)
exit /b %EXIT_CODE%
