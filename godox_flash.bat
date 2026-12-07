@echo off
chcp 65001 >nul
setlocal
set "ROOT=%~dp0"
set "PY=%ROOT%tools\python\python.exe"
if not exist "%PY%" set "PY=python"
if "%~1"=="" (
    echo ==============================================================
    echo   Godox G1 / G2 / G3 统一刷固件工具 (CLI)
    echo ==============================================================
    echo 用法示例:
    echo   godox_flash.bat scan                  扫描已连接的 G1/G2/G3 设备
    echo   godox_flash.bat inspect 固件文件      解析并校验 .fri/.dfu/.bin/.zip
    echo   godox_flash.bat flash 固件文件        自动识别协议并刷入设备
    echo   godox_flash.bat flash 固件文件 --verify   刷写并回读校验(G1/G2)
    echo.
    "%PY%" "%ROOT%flasher\godox_flash.py" scan
    pause
    exit /b %ERRORLEVEL%
)
"%PY%" "%ROOT%flasher\godox_flash.py" %*
