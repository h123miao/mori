# MORI 业务服务（services/api）— 第 02 轮后续修复版

业务服务负责账号、四种聊天、三类日记、任务与提醒、六种报告、穿戴记录、话题候选、记忆回收站，
以及模型服务 8001 的客户端。默认不访问任何模型：**未配置 `MORI_COMPANION_URL` 时全部走本地 mock**；
上游不可用会降级为 mock 并在响应里给出可解释的 `notice`。

- 版本：`1.2.0`（`round2-fix`）；对接模型服务：**双搭子模型服务 `0.2.0`（供应商 mock）**
- 固定测试日期：`2026-12-10 / 2026-12-11`（用 `MORI_NOW` 可控时钟固定），日志验证日期 `2026-12-11`
- 日志：每轮输出带 `round / version / test_date / verified_date`，见
  `test-output.txt`、`replay-output.txt`、`two-port-output.txt`
- **可交付目录**：本目录即完整 `services/api/` 工程；同时提供压缩包 `../mori-services-api-round2.zip`

## 交付清单（干净环境可直接重跑）

```
services/api/
├── app/                    # 业务代码：main/contracts/store/reports/context/companion_client/clock
├── tests/                  # test_api.py + test_round1.py + test_round2.py + conftest.py
├── requirements.txt        # 固定依赖（含 tzdata）
├── pytest.ini
├── .env.example            # 环境变量样例（含录音/穿戴/可控时钟）
├── .gitignore
├── start.sh / start.bat / start_server.py   # 启动脚本（Windows 用 .bat）
├── run_tests.py            # 跑 pytest 并写带版本的日志
├── replay.py               # 自包含脱敏回放（不 import app，单文件可运行）
├── run_two_ports.py        # 8001 + 8000 自启自停联调，写带版本证据日志
├── export_openapi.py       # 导出真实 OpenAPI
├── openapi.json            # 生成的真实 schema，交安卓端
├── model_stub.py           # 双搭子模型服务 0.2.0（供应商 mock）
├── FIXES.md / NOT_PASSED.md
└── data/                   # 独立测试/回放 SQLite 库（不入库）
```

`replay.py`、`model_stub.py` 均为**自包含**：只用标准库 + `httpx/fastapi/uvicorn`，
单独拷到干净机器、cwd 非 `services/api` 也能运行，避免“回放需要 `app` 导入失败”。

## 干净环境重跑

Python 3.11+（本机验证 3.13）。

```bash
cd services/api

# 一键安装固定依赖 + 建表 + 启动（Windows 用 start.bat）
bash start.sh

# 另开终端：单元测试（日志自动写 test-output.txt）
.venv/Scripts/python.exe run_tests.py
# 或 .venv/Scripts/python.exe -m pytest -q

# 单端口脱敏回放（日志写 replay-output.txt）
MORI_NOW=2026-12-10T02:00:00Z .venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
.venv/Scripts/python.exe replay.py

# 8001 + 8000 双端口联调（自启自停，日志写 two-port-output.txt）
.venv/Scripts/python.exe run_two_ports.py

# 导出真实 OpenAPI 给安卓端
.venv/Scripts/python.exe export_openapi.py   # -> openapi.json
```

`GET /healthz` 返回 `{"status":"ok"}`；`GET /v1/version` 返回业务版本、轮次、模型服务
版本/供应商/端口/验证日期与当前时钟。测试库默认 `data/mori_test.sqlite3`，回放库
`data/replay.sqlite3` / `data/replay-standalone.sqlite3`，均不入库版本控制。

## 在 8000 用真实业务代码对接 8001 模型服务 0.2.0

`run_two_ports.py` 用 `start_server.py`（真实 `app.main:app`）启动 8000，用 `model_stub.py`
启动 8001，业务层通过 `MORI_COMPANION_URL` 向 8001 的 `/internal/v1/*` 发真实 HTTP 请求。
8001 内部允许 Mock 供应商；日志头部明确记录：

- **各自端口**：business_port / companion_port
- **实际二进制**：`python_binary=` 解释器路径；`binary=python-source`
- **源码版本**：业务 `version=1.2.0` + `source=services/api/app`；模型服务 `version=0.2.0` + `source=services/api/model_stub.py`
- **供应商**：`provider=mock`（双搭子模型服务内部 Mock 供应商）
- **验证日期**：`verified_date=`（可控时钟固定夹具单独标注 `clock_override=`）

接入真实 8001（替换 stub）步骤：

1. 复制 `.env.example` 为 `.env`，取消注释 `MORI_COMPANION_URL=http://127.0.0.1:8001`。
2. 配置搭子模型：`PUT /v1/companions/{role}/model`，body
   `{"provider_id":"server_configured","model":"<模型名>","api_key":"<密钥>"}`。
   `api_key` **只存在进程内存**，不入库、不回显、不写日志；重启需重填。
3. 8001 实现以下内部路由（JSON）：

| 路由 | 业务层发送 | 8001 返回 |
|---|---|---|
| `POST /internal/v1/turn` | `mode/text/topic/image/audio/personas/provider_configs/context` | `messages[]`、`diary_suggestions[]`、`goal_suggestions[]`、`mode_used` |
| `POST /internal/v1/book` | `role/owner_user_id/name/age/keywords/max_age`（真实模型关键词清空） | `chapters[{age,title,summary}]`、`owner_user_id`（可选） |
| `POST /internal/v1/summary` | 仅本次输入的无个人信息摘要请求 | `title/body` |
| `POST /internal/v1/model/test` | `role/provider_config` | `model_status/message` |
| `GET /version` | 无 | `service/version/provider/source/port/binary/verified_date` |

业务层不会因为模型的 `goal_suggestions` 改账户/任务状态；只有显式
`POST /v1/tasks` 与 `POST /v1/tasks/{id}/confirm` 才产生状态变化。

## 安卓端：OpenAPI 与路由统一

`openapi.json` 是 `app.openapi()` 现场导出的真实 schema（42 条公开路径），可直接导入
Apifox/Postman 或生成客户端。**记忆接口统一用复数 `/v1/memories*`**：

| 安卓端（认准这一套） | 后端兼容别名 | 用途 |
|---|---|---|
| `GET /v1/memories` | `GET /v1/memory` | 记忆列表（可枚举日记/摘要/会话） |
| `DELETE /v1/memories` | `DELETE /v1/memory` | 删除并进入 30 天回收站 |
| `GET /v1/memories/recycle` | `GET /v1/memory/recycle` | 回收站列表（含 `days_remaining`） |
| `POST /v1/memories/recycle/{id}/restore` | 单数同路径 | 恢复（日记/摘要需授权复核） |
| `POST /v1/memories/purge` | `POST /v1/memory/purge` | 可控时钟期满清理 |

两套路径指向同一处理函数，OpenAPI 只列复数。回放含 `[ANDROID]` 标记的请求证据：
App 删除 chat 记忆 → 查回收站 → 恢复。

**约定核对**（回放与测试均覆盖）：
- 提醒需 `consent=true`；撤销授权后 `app/context.py` 不再给模型输入该摘要，缓存即清空。
- 三类日记草稿：`kind=physical/psychological` 本人可编辑确认；`kind=ai`（角色 AI 日记）`readonly=true`，`PATCH` 403。
- 六种报告：`physical/psychological × daily/monthly/yearly`，section ID 保持不变。

## 本轮修复要点（第 02 轮）

1. **可交付工程包**：完整 `services/api/` 目录 + 压缩包；`replay.py` 与 `model_stub.py` 自包含，修复“回放需要 `app` 导入失败”。
2. **8000 对接 8001 0.2.0**：真实业务代码向模型服务发请求，日志明确记录二进制/源码版本、双端口、供应商(mock)、验证日期。
3. **OpenAPI 与路由统一**：导出真实 `openapi.json`；`/v1/memories` 复数统一，兼容单数；核对提醒授权/撤销/三类草稿/六种报告。
4. **人生书与媒体桥接**：`companion_books` 增状态/模型版本/供应商/验证日期，按 `user_id+role` 绑定归属并持久化校验；录音入口 `audio_base64/audio_mime` 桥接模型（原始音频不落库）；GitHub 真实候选 `source_kind=real_github`、新闻 `example` 可区分。
5. **端到端证据**：保留原有 95/98 条回放检查并新增；跑通“高数考完了吗→本人确认→当天和次日报告”与六种报告，全部脱敏验证。

## 验证结果（第 02 轮）

| 项目 | 命令 | 结果 | 证据 |
|---|---|---|---|
| 单元测试 | `run_tests.py` | **32 passed** | `test-output.txt`（round2-fix/1.2.0/2026-12-11） |
| 单端口脱敏回放 | `replay.py` | **116/116 通过**（原 95 + 新 21） | `replay-output.txt` |
| 双端口联调 | `run_two_ports.py` | **125/125 通过**（原 98 + 新 27） | `two-port-output.txt`（含版本证据头） |

双端口额外断言：8001 版本 `0.2.0`、供应商 `mock`、健康可用；请求体无 Bearer、密钥打码、
群聊/旁观无私聊原文、录音桥接已到达 8001；`[ANDROID]` 记忆全流程通过。
三份日志均经明文凭据泄漏核查（无 token/Bearer/api_key 明文）。
未覆盖项见 `NOT_PASSED.md`；逐项改动见 `FIXES.md`。

## 约定速查

- 鉴权：仅 `Authorization: Bearer <token>`，请求体 `user_id` 不参与；所有 SQL 带 `user_id`。
- 错误：`{"error":{"code":"...","message":"..."}}`；集合统一 `{"items":[]}`。
- 首次问答：心理第一章可编辑草稿，生理档案独立表，压力字段可选且与 `concerns` 分开。
- 旁观：暂停期间新一轮返回 `watch_paused`，拒绝正文，换主题恢复。
- 图片：PNG/JPEG/GIF/WebP，头与大小校验（默认 2 MiB）；录音：webm/wav/mpeg/mp4/ogg（默认 5 MiB）；原始媒体只做单轮处理，不落库。
