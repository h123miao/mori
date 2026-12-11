"""测试全局配置：独立测试数据库与每轮日期/版本标记。"""

from __future__ import annotations

import os
from pathlib import Path

from app import __version__, ROUND, clock

API_ROOT = Path(__file__).resolve().parent.parent
TEST_DB = API_ROOT / "data" / "mori_test.sqlite3"

# 没有显式覆盖时使用专用测试库；各测试 fixture 仍可指向 tmp_path 做到逐例隔离。
os.environ.setdefault("MORI_DB_PATH", str(TEST_DB))
os.environ.setdefault("MORI_TEST_DB_PATH", str(TEST_DB))


def pytest_report_header(config) -> str:
    return (
        f"MORI round={ROUND} version={__version__} "
        f"test_date={clock.local_date('Asia/Shanghai').isoformat()} "
        f"clock_override={os.getenv('MORI_NOW', 'off')} "
        f"default_test_db={TEST_DB.relative_to(API_ROOT)}"
    )
