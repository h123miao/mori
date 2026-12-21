# 双栖 MORI

当前为[第十二轮收尾测试版](ROUND12-CLOSE.md)，安卓版本 `0.3.3-r12-final-test`。新用户完成 16 步问卷后，在欢迎页进入双搭子选择。请将安卓与两个服务同步升级。见[第十二轮验收、复现步骤与限制](ROUND12.md)。

主应用的探索包含居民手册、关系和时光。相遇记录在小家 → 全岛足迹下方。保留新版日记。[独立预览](android/islandPreview/README.md)仅用于设计参考。

在 Python 3.12 环境中安装两个 requirements.txt 之后，可以直接运行 `python services/start_round11.py`。它启动本机双服务和公开 RSS 刷新。已有环境变量 DEEPSEEK_API_KEY 时，未单独指定模型的两位搭子使用 DeepSeek。无密钥时聊天使用演示模式。建议在开发机用 USB 执行 `adb reverse tcp:8000 tcp:8000`，在「我的 → 数据源」中填写 `http://127.0.0.1:8000`。服务不直接对外网开放。

选角后在小家页查看四区及森愿树。服务器按北京时间排程，应用关闭时业务服务需继续运行。首页的「搭子闲聊」共用同一份活动记录。场景向下滚动查看对白，按门牌查看档案。未配置服务时，离线演示按本地时刻显示示例。

- [安卓应用](android/)负责页面、交互与设备数据采集。构建步骤见[安卓工程说明](android/README.md)。
- [业务服务](services/api/)负责演示账户、四种聊天、日记、任务、报告与数据授权。对外接口以 [OpenAPI](services/api/openapi.json) 为准。
- [双搭子模型服务](services/companion/)负责模型调用、角色生成、人生书及语音和餐照处理。安卓通过业务服务访问这些能力。

## 启动

在两个终端分别进入 `services/companion`、`services/api`，分别用 Python 3.12 建立虚拟环境并执行 `python -m pip install -r requirements.txt`。

1. 模型服务执行 `python -m uvicorn app.main:app --host 127.0.0.1 --port 8001`。
2. 业务服务设置 PowerShell 环境变量 `$env:MORI_COMPANION_URL='http://127.0.0.1:8001'`，再执行 `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`。
3. 按 [安卓工程说明](android/README.md) 构建 Debug APK，在模拟器安装后选择「真实服务」，地址填 `http://10.0.2.2:8000`。两端的健康检查路径均为 `/healthz`。模型版本可通过 8001 的 `/internal/v1/version` 查看，业务版本可通过 8000 的 `/v1/version` 查看。

业务进程内设置 `MORI_COMPANION_DEFAULT_PROVIDER=deepseek` 并注入 `DEEPSEEK_API_KEY` 后，两位未单独选模的搭子使用同一个 DeepSeek 接入，仍保留各自的角色与上下文。模型默认 `deepseek-flash`，可通过 `MORI_DEEPSEEK_MODEL` 覆盖。单独配置的角色沿用其设置。业务服务和模型服务仅绑定本机，密钥由本机环境提供。

普通话转写由模型进程在本机执行。安装 `python -m pip install -r requirements-voice.txt`，下载并解压 `vosk-model-small-cn-0.22`，把解压后的模型目录设为 `MORI_VOSK_MODEL_PATH`。Android 回复播报取决于设备系统普通话语音引擎。 [Vosk 官方模型列表](https://alphacephei.com/vosk/models)

每个服务可单独运行 `python -m pytest -q`。固定日期复跑业务 `replay.py` 时，在业务服务和回放两个终端使用同一 `MORI_NOW`，并用默认 Mock 配置和隔离数据库。Android 构建和 USB 调试步骤见 [安卓工程说明](android/README.md)。

## 协作

Fork 本仓库，从 `main` 新建分支。第十二轮每人负责一个功能，按需要修改安卓、业务服务和模型服务。交付时附预期行为、基线提交、工作分支或补丁、复测步骤和实际结果，供整合验收。接口变更同时更新 `services/api/openapi.json`，界面变更可附模拟器截图。联调使用合成账号和数据，密钥与设备配置通过本机环境提供。


## 双搭子连接与月历手账

1. 启动业务 API 与模型服务。Android 选择 API 数据源，用展示名创建演示账户。
2. 在「我的 → 搭子的 DeepSeek 连接」提交同一个 DeepSeek API 密钥。服务先执行不包含用户内容的探针，成功后同时配置生理和心理搭子。密钥保存在业务进程内，服务重启后重新连接。远程连接填写 HTTPS 地址，调试可使用模拟器本机映射地址或 USB 转发。
3. 聊天结束时说「我累了」或「拜拜」，确认后创建对话手账。同一结束消息重复提交会返回原日记。服务只整理当前账户、当前私聊里本次会话的用户文字。
4. 「日记」页用月历展示分类色条，点击日期查看摘要、感受、待办、搭子留言。前三项可以编辑，留言只读。「任务分类」支持新建、改名、改色，已有待办随分类更新配色。「其他日记」保留原三类日记入口。
5. 业务端可通过 POST /v1/journal/entries/{entry_id}/todos/{todo_id}/plan 将手账待办加入短期计划，心理报告会读取已保存手账。安卓手账待办支持通过「加入计划」调用该接口。

业务接口见 [OpenAPI](services/api/openapi.json)。回归命令在业务服务目录执行 `python -m pytest tests/test_round7_journal.py -q`。
