# 双栖MORI 第 05 轮联调工程

2026 年 12 月 11 日。安卓版 0.2.2-demo，源码位于 `android`。业务服务以 1.2.0 为基线，模型服务以 0.2.1 为基线。`services/api/openapi.json` 由当前业务代码导出。

## 启动

在两个终端分别进入 `services/companion`、`services/api`，分别用 Python 3.12 建立虚拟环境并执行 `python -m pip install -r requirements.txt`。

1. 模型服务执行 `python -m uvicorn app.main:app --host 127.0.0.1 --port 8001`。
2. 业务服务设置 PowerShell 环境变量 `$env:MORI_COMPANION_URL='http://127.0.0.1:8001'`，再执行 `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`。
3. 按 [安卓工程说明](android/README.md) 构建 Debug APK，在模拟器安装后选择「真实服务」，地址填 `http://10.0.2.2:8000`。两端的健康检查路径均为 `/healthz`。模型版本可通过 8001 的 `/internal/v1/version` 查看，业务版本可通过 8000 的 `/v1/version` 查看。

业务进程内设置 `MORI_COMPANION_DEFAULT_PROVIDER=deepseek` 并注入 `DEEPSEEK_API_KEY` 后，两位未单独选模的搭子使用同一个 DeepSeek 接入，仍保留各自的角色与上下文。模型默认 `deepseek-flash`，可通过 `MORI_DEEPSEEK_MODEL` 覆盖。单独配置的角色沿用其设置。业务服务和模型服务仅绑定本机，密钥由本机环境提供。

普通话转写由模型进程在本机执行。安装 `python -m pip install -r requirements-voice.txt`，下载并解压 `vosk-model-small-cn-0.22`，把解压后的模型目录设为 `MORI_VOSK_MODEL_PATH`。Android 回复播报取决于设备系统普通话语音引擎。 [Vosk 官方模型列表](https://alphacephei.com/vosk/models)

每个服务可单独运行 `python -m pytest -q`。固定日期复跑业务 `replay.py` 时，在业务服务和回放两个终端使用同一 `MORI_NOW`，并用默认 Mock 配置和隔离数据库。Android 构建和 USB 调试步骤见 [安卓工程说明](android/README.md)。

## 协作

Fork 本仓库，从 `main` 新建分支后提交 Pull Request。说明改动涉及的模块、运行过的命令和结果。接口变更同时更新 `services/api/openapi.json`，界面变更可附模拟器截图。联调请使用合成账号和数据，密钥与设备配置通过本机环境提供。
