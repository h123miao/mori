"""同一固定数据在 8001（模型服务替身）+ 8000（业务服务）联跑一遍回放。

用法：
    .venv/Scripts/python.exe run_two_ports.py

产物：two-port-output.txt（脱敏日志）。脚本会自行启动/停止两个端口。
固定夹具：MORI_NOW=2026-12-10T02:00:00Z（上海 12-10 10:00），
          MORI_DB_PATH=data/replay.sqlite3（每次运行前清空）。
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx


def clock_date() -> str:
    return datetime.now(timezone.utc).date().isoformat()


BASE = Path(__file__).resolve().parent
LOG = BASE / "two-port-output.txt"
DB = BASE / "data" / "replay.sqlite3"
NOW = "2026-12-10T02:00:00Z"
BUSY_PORT = int(os.getenv("MORI_PORT", "8000"))
STUB_PORT = int(os.getenv("MORI_STUB_PORT", "8001"))


def wait_ready(url: str, timeout: float = 25.0) -> None:
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        try:
            response = httpx.get(url, timeout=1.0)
            if response.status_code == 200:
                return
            last = str(response.status_code)
        except Exception as exc:  # noqa: BLE001 - 启动阶段连接失败是正常现象
            last = type(exc).__name__
        time.sleep(0.25)
    raise RuntimeError(f"服务在 {timeout}s 内未就绪：{url}（最后状态 {last}）")


def main() -> int:
    DB.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        path = Path(str(DB) + suffix)
        if path.exists():
            path.unlink()

    env = os.environ.copy()
    env.update({
        "MORI_DB_PATH": str(DB),
        "MORI_NOW": NOW,
        "MORI_COMPANION_URL": f"http://127.0.0.1:{STUB_PORT}",
        "MORI_COMPANION_TIMEOUT": "5.0",
        "MORI_STUB_PORT": str(STUB_PORT),
        "MORI_PORT": str(BUSY_PORT),
    })
    replay_env = env.copy()
    replay_env["MORI_BASE_URL"] = f"http://127.0.0.1:{BUSY_PORT}"
    replay_env["MORI_STUB_URL"] = f"http://127.0.0.1:{STUB_PORT}"

    processes: list[subprocess.Popen] = []
    try:
        processes.append(subprocess.Popen(
            [sys.executable, str(BASE / "model_stub.py")], cwd=BASE, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
        ))
        wait_ready(f"http://127.0.0.1:{STUB_PORT}/healthz")
        processes.append(subprocess.Popen(
            [sys.executable, str(BASE / "start_server.py")], cwd=BASE, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
        ))
        wait_ready(f"http://127.0.0.1:{BUSY_PORT}/healthz")

        print(f"# 双端口联调：8001={STUB_PORT} 8000={BUSY_PORT} clock={NOW}", flush=True)
        completed = subprocess.run(
            [sys.executable, str(BASE / "replay.py")], cwd=BASE, env=replay_env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False,
        )
        # 运行期证据头：两端口、实际源码/二进制、供应商、验证日期。二进制从 Python 解释器取。
        with httpx.Client(timeout=5.0) as probe:
            stub_meta = probe.get(f"http://127.0.0.1:{STUB_PORT}/version").json()
            biz_meta = probe.get(f"http://127.0.0.1:{BUSY_PORT}/v1/version").json()
        evidence = (
            "# ===== 第 02 轮双端口联调运行期证据 =====\n"
            f"# verified_date={clock_date()} clock_override={NOW}\n"
            f"# python_binary={sys.executable}\n"
            f"# business_port={BUSY_PORT} source=services/api/app version={biz_meta.get('version')} round={biz_meta.get('round')}\n"
            f"# companion_port={STUB_PORT} service={stub_meta.get('service')} "
            f"version={stub_meta.get('version')} provider={stub_meta.get('provider')} "
            f"binary={stub_meta.get('binary')} source={stub_meta.get('source')}\n"
            "# 供应商说明：8001 内部允许 Mock 供应商；8000 用真实业务代码发请求。\n"
            "############################################\n"
        )
        LOG.write_text(evidence + completed.stdout, encoding="utf-8")
        print(completed.stdout.splitlines()[-1] if completed.stdout else "", flush=True)
        print(f"脱敏日志已写入 {LOG.relative_to(BASE)}", flush=True)
        return completed.returncode
    finally:
        for process in reversed(processes):
            process.terminate()
        for process in reversed(processes):
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()


if __name__ == "__main__":
    sys.exit(main())
