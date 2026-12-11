#!/usr/bin/env python3
"""
真实服务模式回归（需要 8000 上有业务服务；模拟器通过 10.0.2.2 访问宿主机）：
  python api_regression.py [base_url]

覆盖本轮 P0：
  A1 切到真实服务后要求重新建立会话（不沿用 demo 用户）
  A2 建会话成功后进入首页，来源标注为真实服务
  A3 GET 报告：能加载出统计区间（不在主线程抛 NetworkOnMainThreadException）
  A4 POST 聊天：发送后收到服务端回复
  A5 logcat 中不出现 NetworkOnMainThreadException / 主线程护栏报错
"""
import subprocess
import sys
import time

import ui_probe as ui

PKG = "com.mori.app"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://10.0.2.2:8000"
results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(("PASS  " if ok else "FAIL  ") + name + ("  " + detail if detail else ""), flush=True)


def main():
    ui.adb("shell", "pm", "clear", PKG)
    ui.adb("logcat", "-c")
    ui.adb("shell", "am", "start", "-n", f"{PKG}/.MainActivity")
    time.sleep(4)

    # 先走完 Demo 问卷，才能到「我的」里切数据源
    for _ in range(4):
        ui.tap_text("跳过", exact=True, wait=1.0)
    ui.tap_text("确认保存，进入心理日记", wait=2.5)

    ui.tap_text("我的", wait=2.0)
    check("A0 进入我的", "数据源" in ui.screen_text())

    # 打开数据源弹窗并填入地址
    ui.tap_text("数据源", wait=1.5)
    ui.tap_text("业务服务地址", wait=0.6)
    ui.adb("shell", "input", "keyevent", "KEYCODE_MOVE_END")
    for _ in range(40):
        ui.adb("shell", "input", "keyevent", "KEYCODE_DEL")
    ui.type_text(BASE)
    ui.tap_text("切到真实服务", wait=2.0)
    ui.shot("A1_switch_to_api")

    txt = ui.screen_text()
    check("A1 切源后要求重新建立会话（不沿用 demo 用户）",
          "此刻的状态" in txt or "正在建立会话" in txt or "真实服务模式" in txt)

    # 真实模式问卷
    if "此刻的状态" in ui.screen_text():
        for _ in range(4):
            ui.tap_text("跳过", exact=True, wait=1.0)
    ui.tap_text("确认保存，进入心理日记", wait=4.0)
    ui.shot("A2_session_created")

    home = ui.screen_text()
    check("A2a 会话建立后进入首页", "四种对话" in home)
    check("A2b 首页标注真实服务", "真实服务" in home)
    check("A2c 不再出现 demo 账号", "demo-user" not in home)

    # A3 GET 报告
    ui.tap_text("我的", wait=2.0)
    ui.tap_text("本日报告 · 生理", wait=3.0)
    rep = ui.screen_text()
    ui.shot("A3_report_api")
    check("A3a 报告页打开", "本日报告" in rep)
    check("A3b 报告有统计区间", "统计区间" in rep)
    check("A3c 未出现加载失败", "报告加载失败" not in rep)
    ui.back_to_home(marker="我的报告")
    ui.back()

    # A4 POST 聊天
    ui.tap_text("首页", wait=1.5)
    ui.tap_text("生理私聊", wait=2.5)
    ui.tap_text("说点什么", wait=0.6)
    ui.type_text("ApiModeProbe909")
    ui.tap_text("发送", wait=3.0)
    chat = ui.screen_text()
    ui.shot("A4_chat_api")
    check("A4a 己方消息已发出", "ApiModeProbe909" in chat)
    check("A4b 收到服务端回复", "收到，我记下了" in chat)

    # A5 主线程检查
    log = ui.adb("logcat", "-d").stdout or ""
    check("A5a 无 NetworkOnMainThreadException", "NetworkOnMainThreadException" not in log)
    check("A5b 无主线程护栏报错", "网络请求不得在主线程执行" not in log)
    android_fatal = "FATAL EXCEPTION" in log
    check("A5c 无崩溃", not android_fatal)

    failed = [r for r in results if not r[1]]
    print("\n==== 汇总：%d 项，失败 %d 项 ====" % (len(results), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
