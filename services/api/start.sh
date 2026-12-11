#!/usr/bin/env bash
# 干净环境一键启动：创建虚拟环境、安装固定依赖、初始化数据库并启动服务。
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ] && [ ! -x .venv/Scripts/python.exe ]; then
  python -m venv .venv
fi

if [ -x .venv/Scripts/python.exe ]; then
  PY=.venv/Scripts/python.exe
else
  PY=.venv/bin/python
fi

"$PY" -m pip install --disable-pip-version-check -r requirements.txt
exec "$PY" start_server.py
