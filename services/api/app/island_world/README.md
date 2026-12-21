# R12-03 · 世界调度与接口（第三组专属说明）

本包只由第三组维护：时间/空间、后台生活、可见性、事件存储与 `/v1/island/v2` 前端业务接口。
基线 `b9301804d643a170e2bcf5afecdd6f18b4d9b174`，分支 `r12-island-03-ui2`。

## 文件

| 文件 | 职责 |
|---|---|
| `config.py` | 北京时间（走 `app.clock`，可注入 `MORI_NOW`）、16 位居民稳定映射、四区、9 个可配置地点、32 场/日与 7/30/365 上限、预算常量 |
| `residents_public.json` | 随包《居民节点草案.json》的公开白名单（16 人、98 个 stage/text 节点），按 JSON 顺序稳定映射 |
| `store.py` | `r12_world_` 前缀 11 张表、幂等迁移/备份/回滚、事件/日记/关系/坐标/额度/发件箱/模拟 CRUD |
| `facades.py` | 第一/二组 `app.island_life.facade` / `app.island_minds.facade` 探测与可注入替身；正式模式不静默回退 |
| `visibility.py` | 复用于 snapshot / relationships / diaries / events 的同一可见性校验与字段白名单 |
| `scheduler.py` | 只决定相遇条件；逐人询问 `decide`，本地 `reflect`；唯一写入事件/关系/可展示日记；发件箱派发记忆 |
| `simulation.py` | 7/30/365 独立分支、预算预览、暂停/恢复/清理、显式 run 后才生成 |
| `api.py` | `/v1/island/v2` 全部路由与请求模型 |
| `__init__.py` | `router` / `initialize` / `start` / `stop` 生命周期接线 |

## 与旧岛的边界

- 只写 `r12_world_` 表；**不读/写** `island_days`、`island_facts`、`island_usage`、`island_relations`。新旧调度器不对同一世界重复记账。
- 天气与四区成长只读复用 `island_life.weather_and_growth`，规则保留「不因未打卡惩罚用户」。
- `/v1/island`、`/v1/island-life/*`、日记、天气、聊天、选角、报告、健康接口全部保持兼容。

## 执行循环与失败恢复

1. `start()` → `initialize()`（幂等建表、备份、缺列补齐）+ `drain_outbox()`（恢复 pending 记忆写入）。
2. 在线巡检每 60 秒：仅在上游可用且世界已初始化时用 `run_day` 推进当天；上游未交付/预算未设时付费任务关闭。
3. `run_day`：`_candidates` 确定性生成相遇条件 → 逐人 `decide` → 预算三重校验 → `put_event`（UNIQUE(world_id,branch_id,request_id) 防并发/重试重复） → `reflect` 投影 → 关系/日记/发件箱写入 → `consume_quota` → `drain_outbox`。
4. 失败：`decide` 失败不落事件；`remember` 失败保留 `r12_world_outbox` pending 并标 `error_code`，下次巡检或重启后重试；`rollback` 从 `r12w_bak_v*` 恢复。

## 权限

- `view=resident/observer` 由服务端 `r12_world_permissions` 授权决定，仅改 query 不能提权（403 forbidden）。
- `observer` 只读：不触发生成、不改变好感、不读用户私聊/个人手账/健康原文（写入端即禁止进入 world 事件）。
- 无权限条目「完全省略」：不返回标题、数量、占位或存在性提示；跨账号/跨分支不回退到另一个人的缓存。

## 预算与模拟

- 每天 32 场上限（允许少用），一次多人活动计一场；用户主动聊天 `counts_to_quota=0`。
- 预算同时限制 token、调用次数、费用；`token_limit=0` 即余额耗尽，不生成、不透支。
- 7/30/365 理论上限 224/960/11680，**不按上限补齐**；模拟用独立 `sim-UUID` 分支，计时不等于持续运行真实天数，不发真实提醒，清理不影响 `live`。
- `mode=live` 在第一/二组 facade 未交付时直接 `upstream_missing`，关闭付费任务；`local`/替身结果一律标 simulated。

## 约定接口对照

`GET /residents`、`GET /residents/{id}`、`POST /initialize`、`GET /snapshot`、`GET /events/{id}`、
`GET /relationships`、`GET /diaries/{id}`、`POST /simulations`、`GET /simulations/{id}`、
`DELETE /simulations/{id}` 全部提供；另补 `POST /simulations/{id}/pause`、`/resume`、`/run`
与页面联调辅助接口 `/encounters`、`/events/{id}/replay`、`/diaries/{id}/compare`、
`/relationships/evidence`、`/simulations`（预算预览）、`/status`（诊断）。
事件 `diary_entries` 与日记列表 `items` 统一 `{event_id,resident_id,at,excerpt}`。
