"""独立 APIRouter：/internal/v1/island-minds/decide

**不修改 main.py**。总负责人在 ``services/companion/app/main.py`` 增加一行：

```python
from .island_minds import router as island_minds_router
app.include_router(island_minds_router)
```

复用现有 ``providers.select_provider`` / ``ProviderConfig`` 与 DeepSeek 白名单；
密钥只由业务服务从进程环境注入后随内网请求传来，本服务不落日志、不回显。
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter

from ..models import ProviderConfig
from ..providers import GenerationTask, ProviderError, select_provider
from . import prompt

logger = logging.getLogger("mori.companion.island_minds")

router = APIRouter()


def _config(body: dict[str, Any]) -> ProviderConfig | None:
    raw = body.get("provider_config")
    if not isinstance(raw, dict) or not raw.get("provider_id"):
        return None
    try:
        return ProviderConfig.model_validate(raw)
    except Exception:  # noqa: BLE001 - 配置无效时退化为 mock，不回显密钥
        logger.info("island_minds decide config=invalid -> mock")
        return None


@router.post("/internal/v1/island-minds/decide")
def island_minds_decide(body: dict[str, Any]) -> dict[str, Any]:
    """一次只替一位居民决定下一步；失败原因可区分，不伪装 live。"""
    task, material = prompt.build_task(body)
    config = _config(body)
    provider = select_provider(config)
    try:
        raw = provider.generate(task, config)
    except ProviderError as exc:
        logger.info("island_minds decide outcome=upstream_error code=%s", exc.code)
        return {"ok": False, "error": {
            "code": exc.code, "message": exc.message,
            "retryable": exc.code in ("upstream_timeout", "upstream_connection_error", "upstream_http_error"),
        }}
    data = prompt.sanitize(raw, material)
    if data is None:
        logger.info("island_minds decide outcome=invalid_output")
        return {"ok": False, "error": {
            "code": "invalid_model_output", "message": "模型输出不符合决策契约", "retryable": True,
        }}
    # usage：mock 为本地估算，live 时留空由上游 usage 补齐（本组不伪造上游 token）。
    usage_raw = raw.get("usage") if isinstance(raw, dict) and isinstance(raw.get("usage"), dict) else {}
    data["usage"] = {
        "input_tokens": int(usage_raw.get("input_tokens") or 0),
        "output_tokens": int(usage_raw.get("output_tokens") or 0),
    }
    data["mode_used"] = "mock" if provider.is_mock else "live"
    return {"ok": True, "data": data}


@router.get("/internal/v1/island-minds/health")
def island_minds_health() -> dict[str, Any]:
    """只读健康检查，不触发生成。"""
    return {"ok": True, "data": {"service": "island_minds", "status": "ok"}}
