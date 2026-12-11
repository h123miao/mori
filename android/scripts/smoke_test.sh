#!/usr/bin/env bash
# MORI Android 第一轮修复 · 模拟器/真机冒烟验收脚本
# 需要：ANDROID_HOME 已配置、adb 可用、已有运行中的模拟器或真机。
# 用法：bash scripts/smoke_test.sh [可选：设备序列号]
# 说明：脚本只做可自动化的安装/启动/日志抓取与 P0 复现步骤提示；
#       手势操作（发消息、切会话、上滑）需在设备上按下方清单人工完成并录屏。

set -e
APK="app/build/outputs/apk/debug/app-debug.apk"
PKG="com.mori.app"
DEVICE="${1:-}"

if [ -n "$DEVICE" ]; then ADB="adb -s $DEVICE"; else ADB="adb"; fi

echo "=== 0. 设备与版本 ==="
$ADB devices
$ADB shell getprop ro.build.version.release      # Android 版本
$ADB shell getprop ro.build.display.id           # Build ID
$ADB shell getprop ro.product.model              # 设备型号

echo "=== 1. 卸载旧版并安装 ==="
$ADB uninstall "$PKG" 2>/dev/null || true
$ADB install -r "$APK"

echo "=== 2. 启动并抓日志 ==="
$ADB shell am start -n "$PKG/.MainActivity"
$ADB logcat -c
echo "--- 等待 3 秒后抓取 MORI 相关日志（Ctrl-C 停止）---"
sleep 3
$ADB logcat -d | grep -iE "mori|AndroidRuntime|FATAL" | head -60 || true

echo "=== 3. 权限清单核对（期望：INTERNET/RECORD_AUDIO/ACTIVITY_RECOGNITION/health）==="
$ADB shell dumpsys package "$PKG" | grep -iE "android.permission.(INTERNET|RECORD_AUDIO|ACTIVITY_RECOGNITION|health)" | head -20 || true

echo "=== 4. P0 人工复现检查点（请边操作边录屏）==="
cat <<'EOF'
A. 心理私聊发送：PsychPrivateMarker147 → 返回首页 → 切到阿衡 → 发送 PhysDifferent282 → 上滑历史
   期望：生理页全程无 PsychPrivateMarker147（检查点1=刚打开，检查点2=发送后）
B. 三人群聊 / 看搭子聊天 / AI 日记：均无上述两条私聊原文
C. 杀进程重开：已确认问卷与首章保留；各会话仍互不串流
D. 我的→报告：本日/本月/年度 × 生理/心理 六个入口各自落到正确页
E. 12-10 已完成的散步：12-10 报告不出现在昨日回顾；12-11 报告出现且仅一次，可点看依据
F. 切数据源到 http://10.0.2.2:8000：服务不可达时显示实际错误，不回退模拟数据
EOF

echo "=== 5. 录屏（可选，需设备 API>=34 用 screenrecord）==="
echo "手工执行：adb shell screenrecord /sdcard/mori_smoke.mp4  然后 ctrl-C 拉取：adb pull /sdcard/mori_smoke.mp4"
