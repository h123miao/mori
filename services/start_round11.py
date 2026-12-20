"""Start MORI locally. Python 3.12, both requirements files installed."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parent


def main():
    ports = [int(os.getenv("MORI_PORT", "8000")), int(os.getenv("MORI_MODEL_PORT", "8001"))]
    if ports[0] == ports[1]:
        sys.exit("Choose two separate ports.")
    for port in ports:
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                sys.exit(f"Port {port} is occupied. Check existing services first.")
    api_env = dict(os.environ, MORI_COMPANION_URL=f"http://127.0.0.1:{ports[1]}")
    api_env.setdefault("MORI_RSS_AUTOSCRAPE", "1")
    api_env.setdefault("MORI_HOTSPOTS_AUTOSCRAPE", "1")
    if api_env.get("DEEPSEEK_API_KEY"):
        api_env.setdefault("MORI_COMPANION_DEFAULT_PROVIDER", "deepseek")
    children = []
    try:
        for name, port, env in (("companion", ports[1], os.environ), ("api", ports[0], api_env)):
            p = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app",
                                  "--host", "127.0.0.1", "--port", str(port), "--no-access-log"],
                                 cwd=ROOT/name, env=env)
            children.append(p)
            local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for _ in range(80):
                if p.poll() is not None:
                    sys.exit(f"{name} failed to start")
                try:
                    with local.open(f"http://127.0.0.1:{port}/healthz", timeout=1) as resp:
                        if resp.status == 200:
                            break
                except OSError:
                    time.sleep(.25)
            else:
                sys.exit(f"{name} health check timed out")
        print(f"Ready. Android USB: adb reverse tcp:{ports[0]} tcp:{ports[0]}. Ctrl+C stops both.", flush=True)
        while all(p.poll() is None for p in children):
            time.sleep(1)
        sys.exit("One of the services exited.")
    except KeyboardInterrupt:
        pass
    finally:
        for p in reversed(children):
            if p.poll() is None:
                p.terminate()
            p.wait(timeout=10)


if __name__ == "__main__":
    main()
