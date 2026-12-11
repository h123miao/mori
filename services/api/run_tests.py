"""运行 pytest 并把轮次、版本、测试日期写入输出文件（每轮可复核）。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from app import ROUND, __version__, clock

BASE = Path(__file__).resolve().parent
OUT = BASE / "test-output.txt"


def main() -> int:
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"], cwd=BASE,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False,
    )
    header = (
        f"# MORI round={ROUND} version={__version__} "
        f"test_date={clock.local_date('Asia/Shanghai').isoformat()} "
        f"clock_override={os.getenv('MORI_NOW', 'off')}\n"
    )
    body = header + completed.stdout
    OUT.write_text(body, encoding="utf-8")
    print("\n".join(body.splitlines()[-3:]))
    return completed.returncode


if __name__ == "__main__":
    sys.exit(main())
