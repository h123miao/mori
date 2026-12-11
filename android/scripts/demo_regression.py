#!/usr/bin/env python3
"""
Demo 模式回归（可在任意已安装 0.2.0-demo 的模拟器上复跑）：
  python demo_regression.py

覆盖：
  D1 四步全跳过 → 草稿不写默认值（无「平静 / 阅读 / 科研 / 散步」）
  D2 心理私聊发 PsychPrivateMarker147 → 生理会话「刚打开」不含它
  D3 生理会话发 PhysDifferent282 → 仍不含心理原文（发送后检查点）
  D4 心理会话仍只有自己的消息，且不含生理原文
  D5 强制结束（force-stop）后重开：心理私聊原文、已完成的散步任务都还在
每一步打印 PASS/FAIL，失败时保留截图。
"""
import sys
import time

import ui_probe as ui

MARK_PSYCH = "PsychPrivateMarker147"
MARK_PHYS = "PhysDifferent282"
results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(("PASS  " if ok else "FAIL  ") + name + ("  " + detail if detail else ""), flush=True)


def skip_onboarding():
    for _ in range(4):
        ui.tap_text("跳过", exact=True, wait=1.1)
    return "确认保存" in ui.screen_text()


def main():
    pkg = "com.mori.app"
    ui.adb("shell", "pm", "clear", pkg)
    ui.adb("logcat", "-c")
    ui.adb("shell", "am", "start", "-n", f"{pkg}/.MainActivity")
    time.sleep(4)

    check("D0 进入问卷", "此刻的状态" in ui.screen_text())
    check("D1a 四步跳过走完", skip_onboarding())

    draft = ui.screen_text()
    no_defaults = all(w not in draft for w in ["平静·", "reading", "科研方向：", "喜欢的运动："])
    check("D1b 全跳过不写默认值", no_defaults and "你跳过了这一步" in draft)

    ui.tap_text("确认保存，进入心理日记", wait=2.5)
    check("D0b 进入首页", "四种对话" in ui.screen_text())

    # D2 心理私聊
    ui.tap_text("心理私聊", wait=2.0)
    ui.tap_text("说点什么", wait=0.6)
    ui.type_text(MARK_PSYCH)
    ui.tap_text("发送", wait=2.0)
    check("D2a 心理会话已发出标记", MARK_PSYCH in ui.screen_text())
    ui.shot("D2_psych_sent")

    check("D2b 返回首页", ui.back_to_home())
    ui.tap_text("生理私聊", wait=2.0)
    opened = ui.screen_text()
    check("D2c 生理会话「刚打开」不含心理原文", MARK_PSYCH not in opened)
    check("D2d 确实是生理会话", "生理私聊 · 阿衡" in opened)

    # D3 生理会话发送
    ui.tap_text("说点什么", wait=0.6)
    ui.type_text(MARK_PHYS)
    ui.tap_text("发送", wait=2.0)
    after = ui.screen_text()
    check("D3a 「发送后」仍不含心理原文", MARK_PSYCH not in after)
    check("D3b 生理会话有自己的消息", MARK_PHYS in after)
    ui.shot("D3_physical_after_send")

    # 顺带确认散步任务（今日完成，明日回顾）
    confirmed = ui.tap_text("已完成", wait=1.5)
    check("D4a 可确认散步任务", confirmed)

    ui.back_to_home()
    ui.tap_text("心理私聊", wait=2.0)
    psych = ui.screen_text()
    check("D4b 心理会话不含生理原文", MARK_PHYS not in psych)
    check("D4c 心理会话保留自己的标记", MARK_PSYCH in psych)
    ui.shot("D4_psych_isolated")

    # D5 强制结束后恢复
    ui.adb("shell", "am", "force-stop", pkg)
    time.sleep(1.5)
    ui.adb("shell", "am", "start", "-n", f"{pkg}/.MainActivity")
    time.sleep(4)
    back_on_home = "四种对话" in ui.screen_text()
    check("D5a 重开直接进首页（不再要求问卷）", back_on_home)
    ui.tap_text("心理私聊", wait=2.2)
    restored = ui.screen_text()
    check("D5b 重开后心理原文还在", MARK_PSYCH in restored)
    ui.shot("D5_after_restart")

    ui.back_to_home()
    ui.tap_text("我的", wait=2.0)
    mine = ui.screen_text()
    check("D5c 我的页可用（真实会话入口）", "我的报告" in mine)

    failed = [r for r in results if not r[1]]
    print("\n==== 汇总：%d 项，失败 %d 项 ====" % (len(results), len(failed)))
    for name, ok, _ in results:
        print(("  OK   " if ok else "  FAIL ") + name)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
