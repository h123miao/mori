> **第 08 轮（02 穿戴、计划和六种报告及兴趣推荐，`round8/wearable-recommend` / `1.5.0`）**：本轮改动见同目录 `HANDOFF.md`。业务服务新增穿戴来源溯源与逐项指标清单、健康数据授权范围检查、手账待办「加入计划」状态查询、兴趣推荐理由/外部请求开关/来源去重；安卓补「加入计划」按钮与推荐理由渲染（无 Java/Gradle，未编译）。以下为第六轮说明。

# MORI 业务服务（services/api）— 第六轮

业务服务负责账号、四种聊天、三类日记、任务与提醒、六种报告、穿戴记录、话题候选、记忆回收站，
断点人生书、语音桥接，以及模型服务 8001 的客户端。默认不访问任何模型：**未配置 `MORI_COMPANION_URL` 时全部走本地 mock**；
上游不可用会降级为 mock 并在响应里给出可解释的 `notice`。

- 版本：`1.3.0`（`round6/api`，基线第五轮 `73f34bc` / `1.2.0`）；对接模型服务：**双搭子模型服务 `0.2.0`（供应商 mock）**
- 提交范围：**仅 `services/api/`**（含公共 `openapi.json`），本轮只做本地分支与文件交付，由 Codex 验收后统一推送
- 固定测试日期：`2026-12-10 / 2026-12-11`（`MORI_NOW` 可控时钟），日志验证日期 `2026-12-11`
- 接口变更清单：`INTERFACE_CHANGES.md`（先于 `openapi.json` 编写，逐条列路径/方法/请求/响应/权限/错误/兼容）
- 交付说明：`HANDOFF.md`；三份日志 `test-output.txt` / `replay-output.txt` / `two-port-output.txt` 均带 round/version/test_date

## 本轮（第 06 轮）新增能力

按需求顺序落地，全部在 `services/api/` 内：

1. **会话和权限核对**：双角色默认 DeepSeek（`MORI_COMPANION_DEFAULT_PROVIDER=deepseek` + `DEEPSEEK_API_KEY`）、
   四种会话、账号隔离、`request_id` 幂等、群聊/旁观独立授权摘要、记忆曲线（由模型服务指数衰减）、
   30 天回收站保持原行为；单独角色 `PUT /v1/companions/{role}/model` 覆盖仍生效；私聊原文只进入本搭子会话。
2. **穿戴、任务、报告核对**：步数/睡眠/心率/血氧导入去重、来源核验、时间窗、单位映射至生理报告；
   心理报告仅展示实际取得的情绪/压力/元气字段，缺值 `value=null` 且 `source=null`；
   固定时钟验收「高数考完了吗」同意→触发→本人一次确认→当天/次日报告 + 月度规划/上月完成 + 年度目标；
   设备读数只作对话背景，任务状态仅由本人确认端点修改。
3. **首次问答与三类日记核对**：真实问答字段落库、第一章需本人确认才 `use_in_chat`；本人记录可编辑、
   `kind=physical/psychological` AI 草稿可确认、`kind=ai` 角色日记只读；报告只引用 `origin=user & status=confirmed`。
4. **断点人生书与语音桥接**（新增）：
   - `POST /v1/companions/{role}/book/start`（启动/幂等）、`GET .../book/progress`（进度）、`POST .../book/continue`（续写）；
     归属绑定 `user_id+role`，正文 `text/key_facts` 不下发手机，只给逐龄摘要；同参数 start 幂等。
   - `POST /v1/voice/synthesize`（普通话播报，`voice=zh-CN`，Mock 明确说明未发声可复验）；
   - `POST /v1/voice/transcript/confirm`（转写草稿经本人确认后才进入聊天，重复确认 409）；`POST /v1/voice/transcribe` 响应新增 `id/confirmed`。
5. **热点与小家状态**（新增）：话题新增主题/新鲜度/来源故障字段；`GET /v1/topics` 支持 `interest`/`role` 排序，
   过滤不感兴趣、过期降权、来源故障标注；`POST /v1/topics/{id}/interest` 对齐安卓；`GET /v1/room/watch` 提供旁观气泡与带 `basis` 的情绪数据；两位搭子换装状态独立。
6. **安卓兼容别名**：`GET /health`（ping）、`POST /v1/tasks/{id}`（改期）、`POST /v1/reminders/{id}/resume`；
   `GET /v1/companions` 每条新增 `book_progress/book_updated_at/book_max_age`。

## 干净环境重跑

Python 3.11+（本机验证 3.13）。

```bash
cd services/api
bash start.sh                       # Windows 用 start.bat：建 venv + 固定依赖 + 建表 + 启动
.venv/Scripts/python.exe run_tests.py           # pytest，写带版本日期的 test-output.txt
.venv/Scripts/python.exe -m pytest -q           # 等价：48 passed

# 单端口脱敏回放（自启服务，日志 replay-output.txt）
MORI_NOW=2026-12-10T02:00:00Z .venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
.venv/Scripts/python.exe replay.py

# 8001 + 8000 双端口联调（自启自停，日志 two-port-output.txt）
.venv/Scripts/python.exe run_two_ports.py

# 导出真实 OpenAPI 给安卓端（54 条公开路径）
.venv/Scripts/python.exe export_openapi.py
```

测试结果：测试库默认 `data/mori_test.sqlite3`；回放库 `data/replay.sqlite3` /
`data/replay-standalone.sqlite3`；均不入库版本控制。迁移由 `store.init_db()` 在建表时对旧库补列
（`topics.topic` / `topics.source_status`），新表 `lifecycle_books` / `voice_transcripts` 用 `CREATE TABLE IF NOT EXISTS`。

## 8000 用真实业务代码对接 8001 模型服务 0.2.0

`run_two_ports.py` 用 `start_server.py`（真实 `app.main:app`）启动 8000，用 `model_stub.py` 启动 8001，
业务层通过 `MORI_COMPANION_URL` 向 8001 的 `/internal/v1/*` 发真实 HTTP 请求。8001 内部允许 Mock 供应商；
日志头部明确记录：业务/模型各自端口、Python 二进制路径、源码版本（业务 `1.3.0` + `source=services/api/app`，
模型服务 `0.2.0` + `source=services/api/model_stub.py`）、供应商 `provider=mock`、验证日期。

本轮新增的 8001 内部路由（与模型服务 `services/companion/app/main.py` 对齐）：

| 路由 | 业务层发送 | 8001 返回 |
|---|---|---|
| `POST /internal/v1/book/start` | `role/owner_user_id/name/age/keywords/max_age/target_chars/retry_on_failure` | `book_id/status/next_age/total_chars/chapters[]/owner_user_id` |
| `POST /internal/v1/book/generate` | `book_id/max_chapters/retry_on_failure/role/owner_user_id` | 推进后的 `next_age/total_chars/chapters[]` |
| `POST /internal/v1/synthesize` | `text/role/voice/provider_config` | `audio_base64/audio_mime/mode_used/note` |
| `POST /internal/v1/transcribe` | `audio_base64/audio_mime/role` | `text/mode_used/draft/note` |
| `POST /internal/v1/turn` / `book` / `summary` / `model/test` | 保持第五轮契约 | 保持第五轮契约 |

接入真实 8001（替换 stub）：复制 `.env.example` 为 `.env`，设置 `MORI_COMPANION_URL=http://127.0.0.1:8001`。
`api_key` 只进进程内存，不入库/回显/记日志；重启需重填。业务层不因模型的 `goal_suggestions` 改账户/任务状态。

## 安卓端：OpenAPI 与路由统一

`openapi.json` 是 `app.openapi()` 现场导出的真实 schema（54 条公开路径）。记忆接口统一用复数 `/v1/memories*`，
单数 `/v1/memory*` 为兼容别名（`include_in_schema=False`）。完整接口变更见 `INTERFACE_CHANGES.md`。

## 验证结果（第 06 轮）

| 项目 | 命令 | 结果 | 证据 |
|---|---|---|---|
| 单元测试 | `run_tests.py` | **48 passed**（39 基线 + 9 新增） | `test-output.txt`（round6/api/1.3.0） |
| 单端口脱敏回放 | `replay.py` | **152/152 通过**（原 116 + 36） | `replay-output.txt` |
| 双端口联调 | `run_two_ports.py` | **164/164 通过**（原 125 + 39） | `two-port-output.txt`（含版本证据头） |

双端口额外断言：8001 版本 `0.2.0`、供应商 mock、收到断点书启动/语音播报桥接请求、请求体无 Bearer/密钥明文、
群聊/旁观无私聊原文。三份日志均经明文凭据泄漏核查。
**Mock 与真实供应商结果区分**：本机回放/联调均为 **Mock 供应商**（8001 内部 mock，返回值带 `mode_used`），
真实 DeepSeek/Doubao 供应商需配置密钥与外网，列为 `NOT_PASSED.md` 的外部联调项。
未覆盖项见 `NOT_PASSED.md`；逐项改动见 `FIXES.md`。
