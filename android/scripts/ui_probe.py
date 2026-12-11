#!/usr/bin/env python3
"""
adb + uiautomator 的小工具：按文字定位点击、读屏、截图。
被 demo_regression.py / api_regression.py 复用；也可单独调用：
  python ui_probe.py text
  python ui_probe.py tap "下一步" --exact
  python ui_probe.py shot 01_home
"""
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

SDK_ROOT = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
ADB_NAME = "adb.exe" if os.name == "nt" else "adb"
ADB = os.environ.get("ADB") or (
    os.path.join(SDK_ROOT, "platform-tools", ADB_NAME) if SDK_ROOT else ADB_NAME
)
SHOTS = os.environ.get("SHOTS") or os.path.join(os.path.dirname(__file__), "..", "shots")


def adb(*args, timeout=90):
    return subprocess.run([ADB, *args], capture_output=True, text=True,
                          timeout=timeout, encoding="utf-8", errors="replace")


def dump():
    for _ in range(4):
        adb("shell", "uiautomator", "dump", "/sdcard/ui.xml")
        xml = adb("shell", "cat", "/sdcard/ui.xml").stdout or ""
        if xml.strip().startswith("<?xml"):
            return xml
        time.sleep(0.6)
    return ""


def nodes(xml):
    try:
        return list(ET.fromstring(xml).iter("node"))
    except Exception:
        return []


def find(text, exact=False):
    hits = []
    for n in nodes(dump()):
        t = n.get("text") or ""
        d = n.get("content-desc") or ""
        if (t == text if exact else text in t) or (text in d):
            hits.append(n)
    return hits


def center(node):
    m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds"))
    x1, y1, x2, y2 = map(int, m.groups())
    return (x1 + x2) // 2, (y1 + y2) // 2


def tap_text(text, exact=False, index=0, wait=0.9):
    hits = find(text, exact)
    if not hits:
        return False
    x, y = center(hits[min(index, len(hits) - 1)])
    adb("shell", "input", "tap", str(x), str(y))
    time.sleep(wait)
    return True


def type_text(s):
    adb("shell", "input", "text", s.replace(" ", "%s"))


def back(wait=1.2):
    adb("shell", "input", "keyevent", "KEYCODE_BACK")
    time.sleep(wait)


def back_to_home(marker="四种对话", max_try=4):
    """输入法会吃掉第一次返回键，所以循环退到出现首页标志为止。"""
    for _ in range(max_try):
        back()
        if marker in screen_text():
            return True
    return False


def shot(name):
    os.makedirs(SHOTS, exist_ok=True)
    path = os.path.join(SHOTS, name + ".png")
    adb("shell", "screencap", "-p", "/sdcard/s.png")
    subprocess.run([ADB, "pull", "/sdcard/s.png", path], capture_output=True, text=True)
    return path


def screen_text():
    return " | ".join((n.get("text") or n.get("content-desc") or "") for n in nodes(dump()))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "text"
    if cmd == "text":
        print(screen_text())
    elif cmd == "tap":
        print(tap_text(sys.argv[2], exact="--exact" in sys.argv))
    elif cmd == "shot":
        print(shot(sys.argv[2]))
    elif cmd == "back":
        back()
