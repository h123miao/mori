@echo off
REM 干净环境一键启动（Windows cmd）：创建虚拟环境、安装固定依赖、启动服务。
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" python -m venv .venv
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
".venv\Scripts\python.exe" start_server.py
