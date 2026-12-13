"""双搭子模型服务（8001）本地实现，供应商=mock，版本 0.2.0。

本轮 8000 业务服务用真实业务代码向它发 /internal/v1/* 请求；8001 内部允许 Mock
供应商。服务在 /version 暴露运行期证据（源码版本、供应商、端口、验证日期），
并把收到的请求体脱敏记录在内存里，可用 GET /internal/v1/captured 查看，
验证私聊原文没有被送进群聊/旁观等场景。

启动：
    python model_stub.py
自包含：不 import app，单独拷到干净机器、cwd 非 services/api 也能运行。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any

import uvicorn
from fastapi import FastAPI

SERVICE_NAME = "MORI 双搭子模型服务"
SERVICE_VERSION = "0.2.0"
PROVIDER = "mock"
SOURCE = "services/api/model_stub.py"

app = FastAPI(title=SERVICE_NAME, version=SERVICE_VERSION)
CAPTURED: list[dict[str, Any]] = []
SENSITIVE_KEYS = {"api_key", "token", "authorization", "secret", "password"}


def _mask(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: ("***MASKED***" if k.lower() in SENSITIVE_KEYS else _mask(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_mask(v) for v in value]
    if isinstance(value, str):
        if "Bearer " in value:
            return "Bearer ***MASKED***"
        return value
    return value


def _record(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    CAPTURED.append({"path": path, "payload": _mask(payload)})
    return _mask(payload)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "service": "companion-model", "version": SERVICE_VERSION}


@app.get("/version")
def version() -> dict[str, str]:
    """实际源码版本与供应商证据，供 8000 联调日志核对。"""
    port = os.getenv("MORI_STUB_PORT", "8001")
    return {
        "service": SERVICE_NAME,
        "version": SERVICE_VERSION,
        "provider": PROVIDER,
        "source": SOURCE,
        "port": port,
        "binary": "python-source",
        "verified_date": datetime.now(timezone.utc).date().isoformat(),
    }


@app.post("/internal/v1/turn")
def turn(payload: dict[str, Any]) -> dict[str, Any]:
    clean = _record("/internal/v1/turn", payload)
    mode = payload.get("mode", "physical")
    names = {p.get("role"): p.get("name", "搭子") for p in payload.get("personas") or []}
    speaker = "physical" if mode in ("watch", "group") else mode
    name = names.get(speaker, "搭子" if speaker == "physical" else "小栖")
    return {
        "messages": [{
            "speaker": speaker,
            "text": f"[8001 live] {name}：本轮由模型服务生成。",
            "mood": "neutral",
        }],
        "diary_suggestions": [],
        "goal_suggestions": [],   # 模型只产出建议，业务层不会因此改账户或任务状态
        "mode_used": "live",
        "_captured_mode": mode,
        "_captured_audiences": clean.get("context", {}).get("data_authorizations", {}).get("audiences", []),
        # 媒体桥接证据：只回传“收到了什么类型”，不回传原始 base64。
        "_captured_media": {
            "image": bool(payload.get("image_base64")),
            "audio": bool(payload.get("audio_base64")),
        },
    }


@app.post("/internal/v1/book")
def book(payload: dict[str, Any]) -> dict[str, Any]:
    clean = _record("/internal/v1/book", payload)
    max_age = int(clean.get("max_age", 1))
    role = clean.get("role", "physical")
    return {
        "role": role, "status": "ready", "mode_used": "live",
        "owner_user_id": clean.get("owner_user_id"),
        "owner_role": role,
        "chapters": [
            {"age": age, "title": f"{age}岁（8001）", "summary": "模型服务生成的演示年表。"}
            for age in list(range(1, max_age + 1))[:80]
        ],
    }


@app.post("/internal/v1/book/start")
def book_start(payload: dict[str, Any]) -> dict[str, Any]:
    clean = _record("/internal/v1/book/start", payload)
    max_age = int(clean.get("max_age", 18))
    target = int(clean.get("target_chars", 60000))
    role = clean.get("role", "physical")
    name = clean.get("name", "搭子")
    chapters = [
        {
            "age": age, "title": f"{age}岁：和{name}（8001）",
            "summary": "模型服务生成的逐龄摘要，正文不下发手机。",
            "status": "pending", "chars": 0,
        }
        for age in range(1, max_age + 1)
    ]
    return {
        "book_id": f"stub-book-{role}-{max_age}-{target}",
        "role": role, "status": "draft", "next_age": 1,
        "total_chars": 0, "target_chars": target,
        "chapters": chapters, "mode_used": "live",
        "owner_user_id": clean.get("owner_user_id"),
    }


@app.post("/internal/v1/book/generate")
def book_generate(payload: dict[str, Any]) -> dict[str, Any]:
    clean = _record("/internal/v1/book/generate", payload)
    max_chapters = int(clean.get("max_chapters", 8))
    # 确定性断点推进：每轮把 next_age 前移 max_chapters，累计字符按每龄 3000 估算。
    max_age = 18
    next_age = 1 + max_chapters
    chapters = [
        {
            "age": age, "title": f"{age}岁（8001 已生成）",
            "summary": "逐龄摘要（正文仅存模型侧）。", "status": "done", "chars": 3000,
        }
        for age in range(1, min(next_age, max_age + 1))
    ] + [
        {"age": age, "title": f"{age}岁（待续）", "summary": "待生成。", "status": "pending", "chars": 0}
        for age in range(next_age, max_age + 1)
    ]
    return {
        "book_id": clean.get("book_id"), "status": "generating",
        "next_age": next_age, "total_chars": 3000 * (next_age - 1),
        "target_chars": 60000, "chapters": chapters,
        "mode_used": "live", "owner_user_id": clean.get("owner_user_id"),
    }


@app.post("/internal/v1/synthesize")
def synthesize(payload: dict[str, Any]) -> dict[str, Any]:
    clean = _record("/internal/v1/synthesize", payload)
    return {
        "audio_base64": None, "audio_mime": "audio/mpeg", "mode_used": "live",
        "note": f"8001 普通话播报探针：收到 {len(clean.get('text', ''))} 字，供应商 mock 未生成实际音频。",
    }


@app.post("/internal/v1/transcribe")
def transcribe(payload: dict[str, Any]) -> dict[str, Any]:
    clean = _record("/internal/v1/transcribe", payload)
    return {
        "text": "【8001 示例转写】今天想聊聊身体的感觉。",
        "mode_used": "mock", "draft": True,
        "note": "转写草稿，需用户确认后进入聊天。",
    }


@app.post("/internal/v1/summary")
def summary(payload: dict[str, Any]) -> dict[str, Any]:
    _record("/internal/v1/summary", payload)
    return {
        "title": "8001 摘要（mock）", "body": "模型服务只生成建议，不落库。",
        "mode_used": "live",
    }


@app.post("/internal/v1/journal")
def journal(payload: dict[str, Any]) -> dict[str, Any]:
    clean = _record("/internal/v1/journal", payload)
    notes = clean.get("notes", [])
    # Mock 供应商只整理用户原话；不编造感受和待办（待办由本人在 App 端主动添加）。
    return {
        "summary": "\n".join(str(n) for n in notes)[:2000],
        "feelings": "",
        "todos": [],
        "companion_message": "这些是你刚才分享的事情。等你想聊时，我还在。",
        "mode_used": "mock",
    }


@app.post("/internal/v1/model/test")
def model_test(payload: dict[str, Any]) -> dict[str, Any]:
    clean = _record("/internal/v1/model/test", payload)
    return {
        "role": clean.get("role", "physical"),
        "model_status": "ok",
        "message": "8001 探针成功，请求体已脱敏记录。",
        "mode_used": "live",
    }


@app.get("/internal/v1/captured")
def captured(clear: bool = False) -> dict[str, Any]:
    items = list(CAPTURED)
    if clear:
        CAPTURED.clear()
    return {"count": len(items), "items": items}


@app.post("/internal/v1/captured/clear")
def clear_captured() -> dict[str, int]:
    count = len(CAPTURED)
    CAPTURED.clear()
    return {"cleared": count}


if __name__ == "__main__":
    port = int(os.getenv("MORI_STUB_PORT", "8001"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
