"""导出真实 OpenAPI 3.1 schema 给安卓端联调。

运行：
    .venv/Scripts/python.exe export_openapi.py

产物：openapi.json（由 FastAPI app 现场生成，不是手写样例）。
覆盖 /v1/memories* 全部记忆接口、提醒授权、三类日记草稿、六种报告等。
"""

from __future__ import annotations

import json
from pathlib import Path

from app.main import app

BASE = Path(__file__).resolve().parent
OUT = BASE / "openapi.json"


def main() -> None:
    schema = app.openapi()
    OUT.write_text(json.dumps(schema, ensure_ascii=False, indent=2), encoding="utf-8")
    paths = sorted(schema.get("paths", {}).keys())
    print(f"已导出 {OUT.relative_to(BASE)}：{len(paths)} 条路径")


if __name__ == "__main__":
    main()
