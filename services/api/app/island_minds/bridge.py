"""API 侧到 companion 内部路由的桥接（本组文件，不改 companion_client.py）。

复用现有 DeepSeek 配置路径：密钥只由 ``store.default_deepseek_config()``
从进程环境注入，随内网请求发给模型服务；不落日志、不进响应、不新建登录。
"""
from __future__ import annotations

import os
from typing import Any

import httpx

DECIDE_PATH = "/internal/v1/island-minds/decide"


def _url() -> str | None:
    return (os.getenv("MORI_COMPANION_URL") or "").strip().rstrip("/") or None


def _timeout() -> float:
    try:
        return float(os.getenv("MORI_COMPANION_TIMEOUT", "55"))
    except ValueError:
        return 55.0


def _provider_config() -> dict[str, Any]:
    """复用现有服务端 DeepSeek 配置；没有凭据时为空，交给 companion 走 mock。"""
    from .. import store

    try:
        return dict(store.default_deepseek_config() or {})
    except Exception:  # noqa: BLE001 - 配置不可用时退化为无凭据
        return {}


def live_decide(payload: dict[str, Any], material: dict[str, Any]) -> dict[str, Any]:
    """调用 companion 独立 APIRouter；返回结构化结果或可区分的失败原因。"""
    base = _url()
    if not base:
        return {"ok": False, "code": "companion_unconfigured",
                "message": "未配置模型服务地址，本轮走本地决策", "retryable": False}
    body = {
        "common": {k: payload.get(k) for k in
                   ("user_id", "world_id", "branch_id", "resident_id", "at", "request_id")},
        "material": material,
        "remaining_tokens": payload.get("remaining_tokens"),
        "provider_config": _provider_config(),
    }
    try:
        with httpx.Client(timeout=_timeout(), trust_env=False) as client:
            response = client.post(f"{base}{DECIDE_PATH}", json=body)
        response.raise_for_status()
        data = response.json()
    except httpx.TimeoutException:
        return {"ok": False, "code": "upstream_timeout", "message": "模型服务超时", "retryable": True}
    except (httpx.HTTPError, ValueError) as exc:
        return {"ok": False, "code": "upstream_unavailable",
                "message": f"模型服务不可用（{type(exc).__name__}）", "retryable": True}
    if not isinstance(data, dict):
        return {"ok": False, "code": "invalid_upstream", "message": "模型服务返回格式异常", "retryable": True}
    if data.get("ok") is False:
        err = data.get("error") or {}
        return {"ok": False, "code": str(err.get("code") or "upstream_error"),
                "message": str(err.get("message") or "模型服务返回错误"),
                "retryable": bool(err.get("retryable", True))}
    return {"ok": True, "data": data.get("data") if isinstance(data.get("data"), dict) else {}}
