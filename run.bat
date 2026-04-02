@echo off
chcp 65001 >nul
echo ============================================================
echo 临时邮箱监控工具 - 快速启动
echo ============================================================
echo.

REM 检查 Python 是否安装
python --version >nul 2>&1
if errorlevel 1 (
    echo ❌ 未检测到 Python，请先安装 Python 3.7+
    echo 下载地址: https://www.python.org/downloads/
    pause
    exit /b 1
)

REM 检查依赖是否安装
python -c "import requests" >nul 2>&1
if errorlevel 1 (
    echo 📦 正在安装依赖...
    pip install -r requirements.txt
    echo.
)

REM 运行程序
echo 🚀 启动程序...
echo.
python email_receiver.py

pause
