"""统一启动入口：python start_server.py。

读取 .env（如果存在）中的 MORI_HOST / MORI_PORT，先建表再启动 uvicorn。
不覆盖已有数据库；迁移逻辑在 app/store.py:init_db 中。
"""

from __future__ import annotations

import os
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

BASE = Path(__file__).resolve().parent
load_dotenv(BASE / ".env", override=False)


def main() -> None:
    from app import store

    store.init_db()
    host = os.getenv("MORI_HOST", "127.0.0.1")
    port = int(os.getenv("MORI_PORT", "8000"))
    uvicorn.run("app.main:app", host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
