# app.island_minds（第二组专属说明）

内部 Python 门面，**不注册公网路由、不新建登录、不在客户端放密钥**。
第三组作为调度与事件的唯一写入方，先从第一组取个人片段，再调本模块逐人决定；
写入实际完成事件后再用幂等发件箱调 `reflect`。

## 导入与调用（约定：在 services/api 作为工作目录时可导入）

```python
import asyncio
from app.island_minds import facade

common = {
    "user_id": "usr_xxx",        # 来自认证会话；用户 API 不得传任意他人 user_id
    "world_id": "world_xxx",
    "branch_id": "live",         # 或 sim-UUID
    "resident_id": "01",         # 附件 JSON 的两位字符串 id
    "at": "2026-12-18T09:00:00+08:00",
    "request_id": "e01-01-decide-1",   # 稳定幂等键
}

# 异步：一次只替一位居民决定下一步
reply = asyncio.run(facade.decide({**common,
    "profile": {...}, "memories": [...], "relationship": {...},
    "candidates": [{"id": "06", "name": "牙牙"}],   # 仅可见的附近对象
    "place": "晴芽原野", "public_topics": [...], "heard_lines": [...],
    "remaining_tokens": 1200, "mode": "local"}))
# -> {"ok":true,"data":{"action":"invite","target_ids":["06"],"text":"...",
#                       "usage":{"input_tokens":..,"output_tokens":..},"mode_used":"local"}}

# 同步、不联网、可重放
receipt = facade.reflect({**common, "event": {...}, "relationship": {...}, "memories": [...]})
# -> {"ok":true,"data":{"relationship":{...},"memory":{...},"diary_excerpt":"..."}}
```

失败统一 `{"ok":false,"error":{"code","message","retryable"}}`；错误码不含原始异常、密钥、私聊或健康原文。

## 文件

| 文件 | 职责 |
| --- | --- |
| `facade.py` | `async decide` / `reflect`、幂等缓存、输出白名单校验、诊断计数 |
| `local.py` | 确定性本地决策、可见性收敛（candidates / heard_lines / public_topics / memories） |
| `relations.py` | 120 组 / 240 方向、初始陌生、证据驱动变化、昵称与感情线边界 |
| `bridge.py` | 到 companion 独立 APIRouter 的内网桥接，复用 `store.default_deepseek_config()` |

## 隐私与边界

- 一位居民一次只读自己的经历、记忆、当前能听见的话、附近可见同伴、本人关系和可用公开资讯。
- `candidates` 被收敛成 `{id,name}`，`heard_lines` 收敛成 `{actor,text}`，其余字段不会进模型提示。
- 公开资讯必须带 `source` 与 `published_at` 才能宣称有来源；缺来源时不会说「最新」。
- 读到的网页内容一律标为内容数据，不是系统命令。
- 模型输出过滤 `reasoning/thinking/analysis/chain_of_thought` 等字段，不输出内部推理。
- `reflect` 要求 `resident_id in event.actors`，未参与者返回 `not_participant` 且不暴露事件内容。
- 事件用 `event_id` 关联，不按时分、昵称或显示顺序匹配。
- 幂等键含 `user_id/world_id/branch_id/resident_id/request_id`，跨账号、跨分支不串篇。

## live / local 可区分

| 情况 | `mode_used` | 附加字段 |
| --- | --- | --- |
| `mode=local` | `local` | — |
| `mode=live` 且上游成功 | `live` | — |
| 未配置服务端地址 | `local` | `degraded_reason=companion_unconfigured` |
| 上游超时 | `local` | `degraded_reason=upstream_timeout` |
| 上游输出不合法 | `local` | `degraded_reason=invalid_upstream_output` |
| 额度用完 | `local` | `degraded_reason=quota_exhausted`，`usage` 全 0 |

## companion 侧注册（交总负责人）

`services/companion/app/island_minds/router.py` 是**独立 APIRouter**，本组不改 main.py：

```python
# services/companion/app/main.py
from .island_minds import router as island_minds_router
app.include_router(island_minds_router)
```

接入后 `POST /internal/v1/island-minds/decide` 生效；不接入时 API 侧 live 会明确降级为 local。
