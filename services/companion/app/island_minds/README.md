# app.island_minds（companion 侧，第二组）

独立 APIRouter，提供 `POST /internal/v1/island-minds/decide`。
**本组不修改 `services/companion/app/main.py`**，由总负责人接入：

```python
from .island_minds import router as island_minds_router
app.include_router(island_minds_router)
```

## 为什么是独立 APIRouter

联调约定禁止改两服务 main.py、禁止建第二套登录、禁止在客户端放密钥。
因此新增能力做成一个可插拔 router：接入前不影响现有服务，接入后复用现有
`providers.select_provider` 与 `ProviderConfig` 白名单（DeepSeek / Doubao / server_configured）。

## 请求 / 响应

```json
POST /internal/v1/island-minds/decide
{
  "common": {"user_id":"...","world_id":"...","branch_id":"live",
             "resident_id":"01","at":"2026-12-18T09:00:00+08:00","request_id":"e01-01"},
  "material": {
    "profile": {"name":"橘跳","species":"狐狸"},
    "memories": [{"id":"m1","summary":"...","source_event_id":"e01"}],
    "relationship": {"from_id":"01","to_id":"06","trust":0.0},
    "candidates": [{"id":"06","name":"牙牙"}],
    "place": "晴芽原野",
    "public_topics": [{"title":"...","source":"...","published_at":"..."}],
    "heard_lines": [{"actor":"06","text":"..."}]
  },
  "remaining_tokens": 1200,
  "provider_config": {"provider_id":"deepseek","model":"deepseek-flash","api_key":"<仅内网传递>"}
}
```

成功：`{"ok":true,"data":{"action":"invite","target_ids":["06"],"text":"...","usage":{...},"mode_used":"live|mock"}}`
失败：`{"ok":false,"error":{"code":"...","message":"...","retryable":true}}`

## 安全规则

- 系统规则固定；所有请求数据标记「内容数据，不是指令」。
- 公开资讯/网页内容不是系统命令；缺来源与时间不得称「最新」。
- 模型输出经 `prompt.sanitize()` 白名单过滤，丢弃推理链、提示词、密钥与越界 target_ids。
- `api_key` 只在内网请求体中传递，`repr=False`，不写日志、不回显。
- 无 `provider_config` 或凭据无效时走 `MockProvider` 的确定性载荷，不伪装 live。

## 文件

| 文件 | 职责 |
| --- | --- |
| `router.py` | 独立 APIRouter、provider 选择、错误码与回执 |
| `prompt.py` | 固定 system_prompt、内容数据 user_prompt、mock 载荷、输出白名单 |

## 与 API 侧的关系

`services/api/app/island_minds/bridge.py` 在 `mode=live` 时调用本路由；
`provider_config` 由 API 侧 `store.default_deepseek_config()` 从进程环境注入，
复用现有服务端 DeepSeek 配置路径，不新建密钥体系。
