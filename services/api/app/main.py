"""MORI 业务服务：启动、路由与编排。

只在 /v1 暴露业务接口；除 /healthz 与 /v1/session 外全部要求 Bearer token。
客户端传来的 user_id 一律忽略，账号归属只由 token 决定。
"""

from __future__ import annotations

import base64
import binascii
import json
import os
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

import threading
from functools import wraps

from .auth import current_user, fail
from . import meals

from .store import wearable_window
from .journal import router as journal_router, is_farewell

from . import (
    BUILD_REVISION,
    COMPANION_SERVICE_PROVIDER,
    COMPANION_SERVICE_VERSION,
    ROUND,
    __version__,
    animals,
    clock,
    companion_client,
    health,
    hotspots,
    island,
    context as ctx,
    contracts as C,
    reports,
    rss,
    store,
    longterm_memory,
    lifebook,
    personality,
    island_life,
    island_world,
)

load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

ALLOWED_IMAGE_MIME = {
    "image/png": (b"\x89PNG",),
    "image/jpeg": (b"\xff\xd8",),
    "image/gif": (b"GIF8",),
    "image/webp": (b"RIFF",),
}
ALLOWED_AUDIO_MIME = {"audio/webm", "audio/wav", "audio/mpeg", "audio/mp4", "audio/ogg"}
ALLOWED_MOODS = {"neutral", "happy", "angry"}


# Bounded locks serialize role reassignment and daily model writes in this single-worker API.
_story_locks = [threading.RLock() for _ in range(128)]


def story_lock(fn):
    @wraps(fn)
    def locked(*args, **kwargs):
        with _story_locks[hash(kwargs["user"]["user_id"]) % len(_story_locks)]:
            return fn(*args, **kwargs)
    return locked


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.init_db()
    longterm_memory.initialize()
    lifebook.initialize()
    personality.initialize()
    island_life.initialize()
    scheduler = await island.start()
    world_scheduler = await island_world.start()   # 第三组：幂等迁移 + 在线巡检
    try:
        async with rss.scheduler(), hotspots.scheduler():
            yield
    finally:
        await island_world.stop(world_scheduler)
        await island.stop(scheduler)


app = FastAPI(title="MORI business API", version=__version__, lifespan=lifespan)
app.include_router(journal_router, prefix="/v1/journal")
app.include_router(island.router, prefix="/v1")
app.include_router(longterm_memory.router, prefix="/v1")
app.include_router(meals.router, prefix="/v1")
app.include_router(lifebook.router, prefix="/v1")
app.include_router(personality.router, prefix="/v1")
app.include_router(island_life.router, prefix="/v1")
app.include_router(island_world.router, prefix="/v1/island/v2")


@app.exception_handler(HTTPException)
async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail
    if isinstance(detail, dict) and "code" in detail:
        error = {"code": str(detail["code"]), "message": str(detail.get("message", ""))}
    else:
        error = {"code": "http_error", "message": str(detail)}
    return JSONResponse(status_code=exc.status_code, content={"error": error})


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={"error": {"code": "invalid_request", "message": "; ".join(f"{e['loc']}: {e['type']}" for e in exc.errors())[:500]}},
    )


def check_role(value: str) -> str:
    if value not in ("physical", "psychological"):
        fail(400, "invalid_role", "role 只能是 physical 或 psychological")
    return value


def check_mode(value: str) -> str:
    if value not in ("physical", "psychological", "group", "watch"):
        fail(400, "invalid_mode", "mode 只能是 physical、psychological、group、watch")
    return value


def check_kind(value: str) -> str:
    if value not in ("ai", "physical", "psychological"):
        fail(400, "invalid_kind", "kind 只能是 ai、physical、psychological")
    return value


def check_day(value: str | None, field: str = "day") -> date:
    if not value:
        fail(400, "invalid_date", f"{field} 必填，格式 YYYY-MM-DD")
    try:
        return store.parse_day(value)
    except ValueError:
        fail(400, "invalid_date", f"{field} 必须是 YYYY-MM-DD")


def validate_image(image_base64: str | None, image_mime: str | None) -> None:
    if image_base64 is None and image_mime is None:
        return
    if not image_base64 or not image_mime:
        fail(400, "invalid_image", "图片需要同时提供 image_base64 与 image_mime")
    if image_mime not in ALLOWED_IMAGE_MIME:
        fail(400, "invalid_image", "仅支持 image/png、image/jpeg、image/gif、image/webp")
    max_bytes = int(os.getenv("MORI_MAX_IMAGE_BYTES", "2097152"))
    if len(image_base64) > max_bytes * 2:
        fail(413, "image_too_large", "图片 base64 长度超过限制")
    try:
        raw = base64.b64decode(image_base64, validate=True)
    except (binascii.Error, ValueError):
        fail(400, "invalid_image", "image_base64 不是合法的 base64")
    if len(raw) > max_bytes:
        fail(413, "image_too_large", "图片体积超过限制")
    if not raw.startswith(ALLOWED_IMAGE_MIME[image_mime]):
        fail(400, "invalid_image", "图片内容与声明的 MIME 类型不一致")
    if image_mime == "image/webp" and not raw.startswith(b"RIFF"):
        fail(400, "invalid_image", "WebP 图片头不正确")


def validate_audio(audio_base64: str | None, audio_mime: str | None) -> None:
    """录音入口校验：与图片对称，只做格式/体积检查，原始音频不落库。"""
    if audio_base64 is None and audio_mime is None:
        return
    if not audio_base64 or not audio_mime:
        fail(400, "invalid_audio", "录音需要同时提供 audio_base64 与 audio_mime")
    if audio_mime not in ALLOWED_AUDIO_MIME:
        fail(400, "invalid_audio", "仅支持 audio/webm、audio/wav、audio/mpeg、audio/mp4、audio/ogg")
    try:
        raw = base64.b64decode(audio_base64, validate=True)
    except (binascii.Error, ValueError):
        fail(400, "invalid_audio", "audio_base64 不是合法的 base64")
    max_bytes = int(os.getenv("MORI_MAX_AUDIO_BYTES", "5242880"))
    if len(raw) > max_bytes:
        fail(413, "audio_too_large", "录音体积超过限制")


def _topic_id(topic: str | None) -> str | None:
    return f"topic_demo_{topic}" if topic else None


def _today_of(user: dict[str, Any]) -> str:
    return store.user_today(user).isoformat()


AUDIENCES = {"self", "other_companion", "group", "watch", "recommendation", "third_party"}
FREQUENCIES = {"once", "daily", "weekly"}
MEMORY_KINDS = {"diary", "summary", "chat"}


def check_local_datetime(value: str, field: str, timezone_name: str) -> str:
    try:
        store.parse_local(value, timezone_name)
    except (ValueError, TypeError):
        fail(400, "invalid_datetime", f"{field} 必须是可解析的本地时间，如 2026-12-10T09:00")
    return value


def check_audience(value: str) -> str:
    if value not in AUDIENCES:
        fail(400, "invalid_audience", "audience 不在允许列表内")
    return value


def character_keywords(c):
    fields = [c.get(k) for k in ("animal_species", "animal_personality", "animal_identity",
                                 "island_region", "animal_traits")]
    return list(dict.fromkeys([str(x)[:100] for x in fields if x] + c.get("keywords", [])))[:12]


def check_wearable_source(source: str, source_name: str) -> None:
    if source not in ("wearable", "demo"):
        fail(400, "unsupported_source", "source 只能是 wearable 或 demo")
    if not source_name.strip():
        fail(400, "unsupported_source", "source_name 不能为空，需标明数据来源")
    if source == "demo" and "演示" not in source_name and "demo" not in source_name.lower():
        fail(400, "unsupported_source", "demo 记录的 source_name 必须包含“演示”或 demo 标识")
    if source == "wearable" and "演示" in source_name:
        fail(400, "unsupported_source", "真实穿戴记录不能标为演示来源")


def check_memory_kind(value: str) -> str:
    if value not in MEMORY_KINDS:
        fail(400, "invalid_memory_kind", "kind 只能是 diary、summary、chat")
    return value


# ---------- 健康检查与账户 ----------

@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/version")
def version() -> dict[str, str]:
    """运行期版本证据：业务源码版本、轮次、可控时钟，以及对接的 8001 模型服务元数据。"""
    companion_url = (os.getenv("MORI_COMPANION_URL") or "").strip().rstrip("/")
    return {
        "version": __version__,
        "round": ROUND,
        "build_revision": BUILD_REVISION,
        "clock": clock.now_iso(),
        "companion_version": (companion_client.peer_version() or "unavailable") if companion_url else COMPANION_SERVICE_VERSION,
        "companion_provider": ("deepseek" if companion_url and store.default_deepseek_config() else COMPANION_SERVICE_PROVIDER),
        "companion_port": companion_url or "in-process-mock",
        "verified_date": clock.local_date("Asia/Shanghai").isoformat(),
        "source": "services/api/app",
    }


@app.post("/v1/session", response_model=C.SessionOut)
def create_session(payload: C.SessionIn) -> dict[str, Any]:
    user = store.create_user(payload.display_name.strip() or "演示用户", payload.timezone or "Asia/Shanghai")
    return {
        "user_id": user["user_id"],
        "account_id": user["user_id"],
        "token": user["token"],
        "display_name": user["display_name"],
        "timezone": user["timezone"],
        "onboarding_complete": bool(user["onboarding_complete"]),
    }


@app.get("/v1/account", response_model=C.AccountOut)
def get_account(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return {
        "user_id": user["user_id"],
        "account_id": user["user_id"],
        "display_name": user["display_name"],
        "timezone": user["timezone"],
        "onboarding_complete": bool(user["onboarding_complete"]),
    }


@app.post("/v1/onboarding")
def onboarding(payload: C.OnboardingIn, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """首次问答：心理第一章生成可编辑草稿；生理档案另表保存。"""
    onboarding_data = store.get_onboarding(user["user_id"])
    health = payload.health_profile.model_dump()
    # 首次问答没有分享许可，草稿在本地 mock 生成，绝不把身心数据发给真实模型。
    summary = companion_client.mock_summary({
        "kind": "onboarding",
        "facts": [
            {"label": "当前心情", "value": payload.mood or "未填写", "source": "self_report", "day": _today_of(user)},
        ],
        "notes": (
            (payload.interests or [])
            + (payload.concerns or [])
            + [v for v in (payload.emotional_pressure, payload.financial_pressure) if v]
        ),
    })
    draft = store.create_diary(
        user_id=user["user_id"],
        kind="psychological",
        origin="user",  # 用户自己的第一章草稿：允许编辑和确认，不是只读 AI 日记
        role=None,
        title=summary.get("title") or "心理第一章",
        body=summary.get("body") or "",
        day=_today_of(user),
        status="draft",
        readonly=False,
        use_in_chat=False,
    )
    store.save_onboarding(
        user["user_id"], payload.mood, payload.interests, payload.research_topics,
        payload.concerns, health, draft["id"],
        payload.emotional_pressure, payload.financial_pressure,
    )
    store.set_onboarding_complete(user["user_id"])
    return {"draft": draft}


@app.post("/v1/voice/transcribe", response_model=C.VoiceTranscript)
def transcribe_voice(
    audio: UploadFile = File(...), role: str = Form("psychological"),
    user: dict[str, Any] = Depends(current_user),
) -> C.VoiceTranscript:
    role = check_role(role)
    max_bytes = int(os.getenv("MORI_MAX_AUDIO_BYTES", "5242880"))
    data = audio.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        fail(413, "audio_too_large", "录音体积超过限制")
    mime = "audio/mp4" if audio.content_type in ("audio/m4a", "audio/x-m4a") else audio.content_type
    encoded = base64.b64encode(data).decode("ascii")
    validate_audio(encoded, mime)
    try:
        payload = {"audio_base64": encoded, "audio_mime": mime, "role": role}
        result = companion_client.transcribe(payload)
        text = str(result.get("text") or "")
        transcript = store.create_voice_transcript(
            user["user_id"], role, text, str(result.get("mode_used", "mock")),
            draft=bool(result.get("draft", True)),
        )
        return C.VoiceTranscript.model_validate({
            **result, "id": transcript["id"], "confirmed": False,
        })
    except (httpx.HTTPError, ValueError):
        fail(502, "transcription_unavailable", "转写服务暂不可用，请保留录音后重试")


# ---------- 搭子、年表、模型配置 ----------

@app.get("/v1/companions")
def list_companions(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    items = []
    for companion in store.list_companions(user["user_id"]):
        role = companion["role"]
        job = store.get_book_job(user["user_id"], role)
        info = store.life_day_info(user["user_id"], role)
        items.append({
            **companion,
            "born_on": info["born_on"],
            "life_day": info["life_day"],
            "book_progress": store.book_job_progress(user["user_id"], role),
            "book_updated_at": (job or {}).get("updated_at"),
            "book_max_age": (job or {}).get("max_age", 0),
        })
    return {"items": items}


@app.get("/v1/animals")
def list_animals(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """森屿岛 16 只动物与四区成长规则。"""
    return animals.catalog()


@app.post("/v1/companions/animals/select", response_model=C.AnimalSelectOut)
@story_lock
def select_animals(
    payload: C.AnimalSelectIn,
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    """选择两只搭子：一只生活搭子、一只心理搭子；预设与自定义可混搭。

    预设用 animal_id 引用目录；自定义用 custom 对象自由填写物种、名字、性格与世界观。
    两只必须不同（按解析后的 id 判定），同一天开始各自成长。
    """
    def resolve(role: str) -> dict[str, Any] | None:
        structured = getattr(payload, role)
        if structured and structured.custom:
            data = structured.custom.model_dump()
            data["preferred_role"] = role
            try:
                return animals.make_custom_animal(data)
            except ValueError as exc:
                fail(400, "invalid_custom_animal", str(exc))
        animal_id = (
            structured.animal_id if structured and structured.animal_id
            else getattr(payload, f"{role}_animal")
        )
        return animals.animal_by_id(animal_id)

    physical = resolve("physical")
    psychological = resolve("psychological")
    if not physical or not psychological:
        fail(400, "invalid_animal", "动物编号不存在或自定义角色信息不完整")
    if physical["id"] == psychological["id"]:
        fail(400, "duplicate_animal", "两只搭子必须选择不同的动物")
    day = _today_of(user)
    result = store.select_animals(user["user_id"], physical, psychological, day)
    island.schedule_user(user["user_id"])
    for role in ("physical", "psychological"):
        info = store.life_day_info(user["user_id"], role, day)
        result[role] = {**result[role], "born_on": info["born_on"], "life_day": info["life_day"]}
    return {**result, "born_on": day}


@app.put("/v1/companions/{role}", response_model=C.Companion)
def update_companion(
    role: str, payload: C.CompanionIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    role = check_role(role)
    companion = store.update_companion(
        user["user_id"], role, payload.name.strip() or "搭子", payload.age, payload.keywords
    )
    return companion


@app.post("/v1/companions/{role}/book", response_model=C.CompanionBook)
def create_book(
    role: str, payload: C.BookIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    role = check_role(role)
    companion = store.get_companion(user["user_id"], role) or {}
    request: dict[str, Any] = {
        "role": role,
        # 归属绑定：模型书籍按当前账户与搭子角色归属，模型服务回传时带上供持久化校验。
        "owner_user_id": user["user_id"],
        "name": companion.get("name", "搭子"),
        "age": companion.get("age", 24),
        "keywords": character_keywords(companion),
        "max_age": payload.max_age,
    }
    # 真实模型只收到无个人信息的探针式年表请求。
    config = store.provider_configs(user["user_id"]).get(role, {})
    if config.get("api_key"):
        request["keywords"] = []
        request["provider_config"] = config
    result = companion_client.book(request)
    chapters = [
        {"age": int(ch["age"]), "title": str(ch["title"]), "summary": str(ch.get("summary", ""))}
        for ch in result.get("chapters", []) if int(ch.get("age", 0)) <= payload.max_age
    ]
    mode_used = result.get("mode_used", "mock")
    model_version = (
        COMPANION_SERVICE_VERSION if mode_used == "live" else "mock-local"
    )
    provider = (
        COMPANION_SERVICE_PROVIDER if mode_used == "live" else "mock-local"
    )
    # 持久化校验：模型回传的 owner 必须与当前 token 归属一致，否则拒绝落库。
    returned_owner = result.get("owner_user_id")
    if returned_owner not in (None, user["user_id"]):
        fail(409, "book_owner_mismatch", "模型书籍归属与当前账户不一致，已拒绝写入")
    store.save_book(user["user_id"], role, chapters, model_version, provider)
    return store.get_book(user["user_id"], role)


@app.get("/v1/companions/{role}/book", response_model=C.CompanionBook)
def get_book(role: str, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return store.get_book(user["user_id"], check_role(role))


@app.put("/v1/companions/{role}/model", response_model=C.ModelConfigOut)
def set_model(
    role: str, payload: C.ModelConfigIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    role = check_role(role)
    # api_key 只进进程内存；返回值不含密钥，日志也不记录。
    return store.update_model_config(
        user["user_id"], role, payload.provider_id, payload.model.strip() or "default", payload.api_key
    )


@app.post("/v1/companions/{role}/model/test", response_model=C.ModelTestOut)
def test_model(role: str, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    role = check_role(role)
    config = store.provider_configs(user["user_id"]).get(role, {})
    result = companion_client.model_test({"role": role, "provider_config": config})
    status = str(result.get("model_status", "error"))
    companion = store.get_companion(user["user_id"], role) or {}
    if companion.get("provider_id") == "mock":
        shown_status = "mock" if status in ("ok", "mock") else status
    else:
        shown_status = status
    store.set_model_status(user["user_id"], role, shown_status)
    return {"role": role, "model_status": shown_status, "message": str(result.get("message", ""))}


@app.post("/v1/companions/model/connect", response_model=C.SharedModelOut)
def connect_model(payload: C.SharedModelIn, user: dict[str, Any] = Depends(current_user)):
    key = payload.api_key.get_secret_value().strip()
    if not key:
        fail(400, "missing_key", "请输入 DeepSeek API 密钥")
    model = os.getenv("MORI_DEEPSEEK_MODEL", "").strip() or "deepseek-flash"
    config = {"provider_id": "deepseek", "model": model, "api_key": key}
    probe = companion_client.model_test({"role": "physical", "provider_config": config})
    if probe.get("model_status") != "live":
        fail(400, "model_connection_failed", "DeepSeek 未连接，请检查密钥、账户额度与服务网络")
    store.connect_shared_deepseek(user["user_id"], model, key)
    return {"roles": ["physical", "psychological"], "model_status": "live", "model": model}


# ---------- 四种聊天 ----------

@app.get("/v1/chat/{mode}")
def get_chat(mode: str, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return {"items": store.list_messages(user["user_id"], check_mode(mode))}


@app.get("/v1/chat/watch/state", response_model=C.WatchPauseOut)
def get_watch_state(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """旁观状态：暂停后不再产生新一轮，换主题即恢复并触发新对话。"""
    return {"mode": "watch", "paused": store.get_watch_paused(user["user_id"])}


@app.post("/v1/chat/watch/pause", response_model=C.WatchPauseOut)
def pause_watch(
    payload: C.WatchPauseIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    return {
        "mode": "watch",
        "paused": store.set_watch_paused(user["user_id"], payload.paused),
    }


@app.post("/v1/chat/{mode}/turn", response_model=C.ChatTurnOut)
def chat_turn(
    mode: str, payload: C.ChatTurnIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    mode = check_mode(mode)
    user_id = user["user_id"]
    cached = store.get_turn_response(user_id, payload.request_id)
    if cached:
        return cached
    if mode == "watch" and store.get_watch_paused(user_id):
        fail(409, "watch_paused", "旁观已暂停，先恢复或更换主题后再开始新一轮")

    text = (payload.text or "").strip()
    if mode == "watch":
        if text:
            fail(400, "watch_rejects_text", "watch 会话不接受用户正文，只能用 topic 启动一轮")
        if not payload.topic:
            fail(400, "topic_required", "watch 会话需要 topic")
    elif not text and not payload.image_base64 and not payload.audio_base64:
        fail(400, "empty_input", "普通聊天需要文字、图片或录音")
    validate_image(payload.image_base64, payload.image_mime)
    validate_audio(payload.audio_base64, payload.audio_mime)

    today = _today_of(user)
    personas = [
        {
            "role": c["role"], "name": c["name"], "age": c["age"], "keywords": character_keywords(c),
        }
        for c in store.list_companions(user_id)
    ]
    scopes = [mode] if mode in ("physical", "psychological") else ["physical", "psychological"]
    open_tasks = [t for scope in scopes for t in store.pending_today(user_id, today, scope)]

    # 一次性提醒：只在用户同意且任务时点已到时触发；读数不会触发也不会自动完成任务。
    reminder_prompts: list[dict[str, Any]] = []
    reminder_context: list[dict[str, Any]] = []
    for reminder in store.due_reminders(user_id, user):
        reminder_context.append({
            "reminder_id": reminder["id"], "task_id": reminder["task_id"],
            "title": reminder["title"], "trigger_at": reminder["trigger_at"],
            "frequency": reminder["frequency"],
        })
        if store.record_reminder_event(
            user_id, reminder, "triggered", f"任务时点已到：{reminder['title']}"
        ):
            reminder_prompts.append(C.ReminderPrompt(
                reminder_id=reminder["id"], task_id=reminder["task_id"],
                text=reminder["title"], trigger_at=reminder["trigger_at"],
                frequency=reminder["frequency"], consent=bool(reminder["consent"]),
            ).model_dump())

    context_payload = ctx.assemble(
        user, mode,
        request_id=payload.request_id, text=text, topic=payload.topic,
        share_summary=payload.share_summary, personas=personas,
        open_tasks=open_tasks, reminders=reminder_context, today=today,
        topic_candidates=store.list_topics(user_id),
    )
    if mode == "physical" and payload.share_wearable:
        step_facts = [
            {"id": f"wearable_steps_{index}", "label": f"步数（{record['source_name']}）"[:80],
             "value": f"{record['value']} 步", "source": "wearable", "day": today}
            for index, record in enumerate(health.readable_observations(user_id, "physical", today, today))
            if not health.is_missing(record.get("value")) and record["metric_key"] == "steps"
        ]
        context_payload = {**context_payload, "facts": [*context_payload["facts"], *step_facts[:20]]}

    # 第 12 轮：健康指标只作提醒线索。任务是否完成必须由用户确认，绝不因心率/压力变化自动完成。
    exam_prompt = health.exam_completion_hint(user_id, mode, today)
    if exam_prompt["eligible"]:
        context_payload = {
            **context_payload,
            "gentle_prompt_hint": {
                "text": exam_prompt["suggested_question"],
                "signals": exam_prompt["signals"],
                "task_id": exam_prompt["task_id"],
                "rule": "仅作提醒线索；需用户明确确认后才可标记任务完成，不据此断言完成/情绪/疾病。",
            },
        }
    configs = store.provider_configs(user_id)
    request: dict[str, Any] = {
        "mode": mode,
        "text": text or None,
        "topic": payload.topic,
        "image_base64": payload.image_base64,
        "image_mime": payload.image_mime,
        "audio_base64": payload.audio_base64,
        "audio_mime": payload.audio_mime,
        "personas": context_payload["companions"],
        "provider_configs": {role: configs[role] for role in scopes if role in configs},
        "context": context_payload,
    }

    missing_key = any(
        configs.get(role, {}).get("provider_id", "mock") != "mock" and not configs[role].get("api_key")
        for role in scopes
    )
    if missing_key:
        result = companion_client.mock_turn(request)
        result["notice"] = "模型密钥缺失（重启后需重填），已使用 mock；未发送任何身心数据。"
    else:
        result = companion_client.turn(request)

    incoming: list[dict[str, Any]] = []
    if mode != "watch":
        if text:
            incoming.append({"speaker": "user", "text": text, "mood": "neutral"})
        elif payload.image_base64:
            incoming.append({
                "speaker": "user", "text": f"[图片：{payload.image_mime}]（仅本轮处理）", "mood": "neutral",
            })
        elif payload.audio_base64:
            incoming.append({
                "speaker": "user", "text": f"[录音：{payload.audio_mime}]（仅本轮处理）", "mood": "neutral",
            })
    tid = _topic_id(payload.topic)
    model_messages = []
    for msg in result.get("messages", []):
        item = {
            "speaker": msg.get("speaker") if msg.get("speaker") in ("physical", "psychological") else "physical",
            "text": str(msg.get("text", "")),
            "mood": msg.get("mood") if msg.get("mood") in ALLOWED_MOODS else "neutral",
            "topic_id": tid,
        }
        model_messages.append(item)
    stored = store.add_messages(user_id, mode, incoming + model_messages)

    drafts = []
    for suggestion in result.get("diary_suggestions", []):
        kind = suggestion.get("kind") if suggestion.get("kind") in ("ai", "physical", "psychological") else "ai"
        role = suggestion.get("role")
        if role not in ("physical", "psychological"):
            role = kind if kind in ("physical", "psychological") else None
        # 生理/心理 AI 草稿：本人可确认可编辑；角色 AI 日记：只读。
        editable = kind in ("physical", "psychological")
        drafts.append(store.create_diary(
            user_id=user_id,
            kind=kind,
            origin="ai",
            role=role,
            title=str(suggestion.get("title", "AI 日记草稿")),
            body=str(suggestion.get("body", "")),
            day=today,
            status="draft",
            readonly=not editable,
            use_in_chat=False,
        ))

    goal_suggestions = []
    for goal in result.get("goal_suggestions", []):
        goal_suggestions.append({
            "scope": goal.get("scope", "physical"),
            "horizon": goal.get("horizon", "short"),
            "title": str(goal.get("title", "")),
            "due_date": goal.get("due_date") or today,
        })

    response = {
        "messages": stored,
        "journal_anchor_id": stored[0]["id"] if stored and mode in ("physical", "psychological") and is_farewell(text) else None,
        "task_prompts": open_tasks,
        "drafts": drafts,
        "mode_used": result.get("mode_used", "mock"),
        "notice": result.get("notice") or (
            "模型未完成本轮请求，已使用演示回复。" if result.get("degraded_reason") else None
        ),
        # 模型建议不落库、不确认；用户明确 POST /v1/tasks 后才成为任务。
        "goal_suggestions": goal_suggestions,
        "reminder_prompts": reminder_prompts,
        "context_diagnostic": ctx.diagnostic(),
        # 健康线索：仅提示"可以问一句"，任务完成仍走 /v1/tasks/{id}/confirm 由用户确认。
        "exam_prompt": exam_prompt if exam_prompt["eligible"] else None,
    }
    store.save_turn_response(user_id, payload.request_id, mode, response)
    return response


@app.post("/v1/companions/{role}/life-diary", response_model=C.LifeDiaryOut)
@story_lock
def create_life_diary(
    role: str,
    payload: C.LifeDiaryIn,
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    """Generate today's fictional diary and show it in the companion chat dialog.

    The companion's generation day is the day-zero anchor. Same-day calls are
    idempotent via request_log, so the dialog never duplicates a diary.
    """
    role = check_role(role)
    user_id = user["user_id"]
    day = payload.day or _today_of(user)
    info = store.life_day_info(user_id, role, day)
    request_id = f"life-diary-{role}-{day}"
    cached = store.get_turn_response(user_id, request_id)
    if cached:
        return cached

    companion = store.get_companion(user_id, role)
    if not companion:
        fail(404, "companion_not_found", "搭子不存在")
    # 优先使用落库的完整角色 JSON（自定义角色含世界观/职业/道具/外形），
    # 旧数据或预设则回退到目录查询，保证历史账号平滑迁移。
    animal = store.companion_animal(companion) or animals.animal_by_id(companion.get("animal_id"))
    signals = store.island_signals(user_id, info["day"])
    if animal and info["day"] <= clock.local_date("Asia/Shanghai").isoformat():
        # Only fictional actions, never private text or the user's weather.
        visits = island.snapshot(info["day"], user)["events"]
        signals["island_visits"] = [f"{v['time']} {animals.REGION_KEYS[v['region']] if v['region']<4 else '森愿树'} {v['title']}"
                                     for v in visits if animal["id"] in v["actors"] and v["category"] != "关于我"]
    configs = store.provider_configs(user_id)
    config = configs.get(role) or {"provider_id": "mock", "model": "mock"}
    model_payload = {
        "role": role,
        "role_label": "生活搭子" if role == "physical" else "心理搭子",
        "name": companion["name"],
        "age": companion["age"],
        "keywords": companion["keywords"],
        "day": info["day"],
        "day_index": info["day_index"],
        "previous_diaries": store.recent_life_diaries(user_id, role, info["day"]),
        "animal": animal,
        "island_signals": signals,
        "provider_config": config,
    }
    result = companion_client.life_diary(model_payload)
    title = str(result.get("title") or "一件小事")[:150]
    summary = str(result.get("summary") or "")[:500] or f"第 {info['life_day']} 天，{companion['name']}记下了一件小事。"
    text = str(result.get("text") or "")[:6000]
    if not text:
        fail(503, "life_diary_unavailable", "成长日记暂不可用，请稍后重试")

    animal_cn = (animal or {}).get("name_cn") or companion["name"]
    animal_en = (animal or {}).get("name_en") or ""
    region = (animal or {}).get("region") or animals.ISLAND_NAME
    region_effect = (animal or {}).get("region_effect") or animals.TREE_RULE
    display_name = f"{animal_cn}（{animal_en}）" if animal_en else animal_cn

    diary = store.create_diary(
        user_id=user_id,
        kind="ai",
        origin="ai",
        role=role,
        title=f"第 {info['life_day']} 天 · 森屿岛 {region} · {display_name} · {title}",
        body=text,
        day=info["day"],
        status="confirmed",
        readonly=True,
        use_in_chat=False,
    )
    dialog_text = (
        f"【第 {info['life_day']} 天日记 · 森屿岛 {region} · {display_name} · {info['display_age']} 岁】"
        f"{title}\n{text}"
    )
    messages = store.add_messages(user_id, role, [{
        "speaker": role,
        "text": dialog_text,
        "mood": "neutral",
        "topic_id": f"life-diary-{role}-{info['day']}",
    }])
    stored = store.upsert_life_diary(
        user_id,
        role,
        info,
        {**result, "title": title, "summary": summary, "text": text},
        diary_id=diary["id"],
        message_id=messages[0]["id"],
    )
    response = {
        "role": role,
        "day": info["day"],
        "born_on": info["born_on"],
        "day_index": info["day_index"],
        "life_day": info["life_day"],
        "display_age": info["display_age"],
        "title": title,
        "summary": summary,
        "text": text,
        "source": stored["source"],
        "mode_used": stored["mode_used"],
        "diary_id": diary["id"],
        "message_id": messages[0]["id"],
        "animal_id": (animal or {}).get("id"),
        "animal_name_cn": animal_cn,
        "animal_name_en": animal_en or None,
        "animal_species": (animal or {}).get("species"),
        "animal_color": (animal or {}).get("color"),
        "animal_identity": (animal or {}).get("identity"),
        "animal_custom": bool((animal or {}).get("custom")),
        "island_region": region,
        "island_effect": region_effect,
        "notice": result.get("notice"),
    }
    store.save_turn_response(user_id, request_id, role, response)
    return response


# ---------- 日记 ----------

@app.get("/v1/diaries/{kind}")
def get_diaries(
    kind: str,
    role: str | None = Query(default=None),
    origin: str | None = Query(default=None, description="user=我的记录，ai=AI 总结"),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    kind = check_kind(kind)
    if role is not None:
        role = check_role(role)
    if origin is not None and origin not in ("user", "ai"):
        fail(400, "invalid_origin", "origin 只能是 user 或 ai")
    return {
        "items": store.list_diaries(user["user_id"], kind=kind, role=role, origin=origin)
    }


@app.post("/v1/diaries/{kind}")
def create_diary(
    kind: str, payload: C.DiaryIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    kind = check_kind(kind)
    if kind == "ai":
        fail(403, "ai_diary_readonly", "AI 日记只读，不能由用户创建")
    check_day(payload.day)
    return store.create_diary(
        user_id=user["user_id"],
        kind=kind,
        origin="user",
        role=None,
        title=payload.title,
        body=payload.body,
        day=payload.day,
        status="confirmed",
        readonly=False,
        use_in_chat=payload.use_in_chat,
        archive_tag=payload.archive_tag,
        is_example=payload.example,
    )


@app.patch("/v1/diaries/{diary_id}")
def patch_diary(
    diary_id: str, payload: C.DiaryPatch, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    diary = store.get_diary(user["user_id"], diary_id)
    if not diary:
        fail(404, "not_found", "日记不存在")
    if diary["kind"] == "ai" or diary["readonly"]:
        fail(403, "ai_diary_readonly", "角色 AI 日记只读；生理/心理 AI 草稿可由本人确认和编辑")
    changes = payload.model_dump(exclude_unset=True)
    target_status = changes.get("status") or diary["status"]
    if changes.get("use_in_chat") is True and target_status != "confirmed":
        fail(400, "diary_not_confirmed", "先确认草稿，才能标记为可用于对话")
    updated = store.update_diary(user["user_id"], diary_id, changes)
    return updated


# ---------- 任务 ----------

@app.get("/v1/tasks")
def get_tasks(
    scope: str | None = Query(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    if scope is not None:
        scope = check_role(scope)
    return {"items": store.list_tasks(user["user_id"], scope)}


@app.post("/v1/tasks", response_model=C.Task)
def create_task(payload: C.TaskIn, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    check_day(payload.due_date, "due_date")
    parent = None
    if payload.parent_id:
        parent = store.get_task(user["user_id"], payload.parent_id)
        if not parent:
            fail(404, "not_found", "父任务不存在")
        if parent["scope"] != payload.scope:
            fail(400, "scope_mismatch", "子任务必须与父任务同一范围")
    return store.create_task(
        user["user_id"], payload.scope, payload.horizon, payload.title, payload.due_date, payload.parent_id
    )


@app.post("/v1/tasks/{task_id}/confirm", response_model=C.Task)
def confirm_task(
    task_id: str, payload: C.TaskConfirmIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    task = store.get_task(user["user_id"], task_id)
    if not task:
        fail(404, "not_found", "任务不存在")
    previous = store.get_task_event_any(payload.event_id)
    if previous:
        if previous["user_id"] != user["user_id"]:
            fail(409, "event_id_conflict", "event_id 已被其他账户使用")
        return json.loads(previous["response_json"])
    check_day(payload.confirmed_on, "confirmed_on")
    updated = dict(task)
    updated["status"] = payload.status
    updated["confirmed_on"] = payload.confirmed_on
    return store.confirm_task(
        user["user_id"], task_id, payload.event_id, payload.status, payload.confirmed_on, updated
    )


# ---------- 报告 ----------

@app.get("/v1/reports/{period}", response_model=C.Report)
def get_report(
    period: str,
    scope: str = Query(default="physical"),
    anchor: str | None = Query(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    if period not in ("daily", "monthly", "yearly"):
        fail(400, "invalid_period", "period 只能是 daily、monthly、yearly")
    scope = check_role(scope)
    anchor_date = store.parse_day(anchor) if anchor else store.user_today(user)
    anchor_s = anchor_date.isoformat()
    version = int(user["data_version"])
    cached = store.get_report_cache(user["user_id"], period, scope, anchor_s, version)
    if cached:
        return cached
    report = reports.build_report(user, period, scope, anchor_date)
    store.set_report_cache(user["user_id"], period, scope, anchor_s, version, report)
    return report


# ---------- 穿戴、话题、小家 ----------

@app.get("/v1/wearables/status", response_model=C.WearableStatusOut)
@app.get("/v1/wearables/state", response_model=C.WearableStatusOut)
def wearable_status(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    start, end = wearable_window(user)
    today = _today_of(user)
    records = store.list_wearables(user["user_id"], today, today)
    real = [r for r in records if r["source"] == "wearable"]
    unavailable = os.getenv("MORI_WEARABLE_UNAVAILABLE", "") in ("1", "true", "True")
    # 第 08 轮：逐项列出设备可导出的生理/心理指标；读不到的心理指标明确「暂无记录」，
    # 只用真实穿戴记录（demo 不混入），来源/采集时间/时区/授权范围随项返回。
    metrics = store.wearable_metrics_inventory(user["user_id"], start.isoformat(), end.isoformat())
    return {
        "available": bool(real) and not unavailable,
        "reason": "device_unavailable" if unavailable else ("no_recent_data" if not real else None),
        "source": real[0]["source"] if real else None,
        "source_name": real[0]["source_name"] if real else None,
        "last_sync_at": max((r.get("collected_at") or r["created_at"] for r in real), default=None),
        "window_start": start.isoformat(),
        "window_end": end.isoformat(),
        "metrics": metrics,
    }


@app.post("/v1/wearables/import", response_model=C.WearableImportOut)
def import_wearables(
    payload: C.WearableImportIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, int]:
    if os.getenv("MORI_WEARABLE_UNAVAILABLE", "") in ("1", "true", "True"):
        fail(503, "wearable_unavailable", "穿戴设备当前不可用，未写入任何记录")
    start, end = wearable_window(user)
    records = []
    for rec in payload.records:
        day = check_day(rec.day)
        if not rec.metric_key.strip():
            fail(400, "invalid_metric", "metric_key 不能为空")
        check_wearable_source(rec.source, rec.source_name)
        if not (start <= day <= end):
            fail(400, "outside_time_window", f"日期需在 {start} 至 {end} 的时间窗内")
        records.append(rec.model_dump())
    accepted, updated, unchanged = store.import_wearables(user["user_id"], records)
    return {"accepted": accepted, "updated": updated, "unchanged": unchanged}


# ---------- 第十二轮：运动健康真实接入 ----------

def _connection_out(user_id: str) -> dict[str, Any]:
    conn = health.get_connection(user_id) or {
        "status": "unbound", "provider": "none", "authorized_scopes": [],
        "physical_access": True, "psychological_access": True,
        "source_name": None, "external_account": None, "last_sync_at": None,
        "last_sync_status": None, "revoked_at": None,
    }
    return {
        **conn,
        "can_read_physical": health.can_access(user_id, "physical"),
        "can_read_psychological": health.can_access(user_id, "psychological"),
        "note": "演示数据不是真实同步；真实读数需健康连接为 connected 且来源可溯源。",
    }


@app.get("/v1/health/capabilities", response_model=C.HealthCapabilityListOut)
def health_capabilities(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """官方开放能力清单：明确哪些可申请、哪些需派生、哪些需手动补录。"""
    return {"items": health.catalog_out()}


@app.get("/v1/health/connection", response_model=C.HealthConnectionOut)
def health_connection(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return _connection_out(user["user_id"])


@app.post("/v1/health/connect", response_model=C.HealthConnectionOut)
def health_connect(
    payload: C.HealthConnectIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    """建立绑定并记录授权范围。

    注意：这里只登记"用户已在客户端完成授权"这一事实与范围，不伪造任何读数。
    真实读数须由客户端读取后通过 /v1/health/sync 提交，并带 external_id/collected_at 溯源。
    """
    if not payload.source_name.strip():
        fail(400, "invalid_source", "source_name 不能为空")
    if not payload.physical_access and not payload.psychological_access:
        fail(400, "no_access", "至少需要允许一个搭子访问健康数据")
    health.upsert_connection(
        user["user_id"], provider=payload.provider, status="connected",
        source_name=payload.source_name.strip(), external_account=payload.external_account,
        authorized_scopes=payload.authorized_scopes,
        physical_access=payload.physical_access, psychological_access=payload.psychological_access,
        revoked_at=None, last_sync_status="connected",
    )
    return _connection_out(user["user_id"])


@app.post("/v1/health/access", response_model=C.HealthConnectionOut)
def health_access(
    payload: C.HealthAccessIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    """分别控制生理/心理搭子的数据访问权限。"""
    if payload.physical_access is None and payload.psychological_access is None:
        fail(400, "no_change", "至少提供一个访问开关")
    conn = health.get_connection(user["user_id"])
    if not conn:
        fail(409, "not_connected", "尚未绑定健康连接")
    fields: dict[str, Any] = {}
    if payload.physical_access is not None:
        fields["physical_access"] = payload.physical_access
    if payload.psychological_access is not None:
        fields["psychological_access"] = payload.psychological_access
    if not fields.get("physical_access", conn["physical_access"]) and not fields.get(
        "psychological_access", conn["psychological_access"]
    ):
        fail(400, "no_access", "至少需要允许一个搭子访问健康数据")
    health.upsert_connection(user["user_id"], **fields)
    return _connection_out(user["user_id"])


@app.post("/v1/health/revoke", response_model=C.HealthConnectionOut)
def health_revoke(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """撤销授权：立即拒绝读取，聊天上下文与报告同步排除。"""
    health.revoke_connection(user["user_id"])
    return _connection_out(user["user_id"])


@app.post("/v1/health/unbind", response_model=C.HealthConnectionOut)
def health_unbind(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    health.unbind_connection(user["user_id"])
    return _connection_out(user["user_id"])


@app.post("/v1/health/sync", response_model=C.HealthSyncOut)
def health_sync(
    payload: C.HealthSyncIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    """增量/历史补同步。未连接或已撤销时拒绝写入，绝不绕过授权。"""
    clean = []
    for rec in payload.records:
        day = rec.day or health.beijing_day(rec.collected_at, "")
        clean.append({
            "day": day, "metric_key": rec.metric_key, "value": rec.value, "unit": rec.unit,
            "source": rec.source,
            "source_name": rec.source_name, "external_id": rec.external_id,
            "collected_at": rec.collected_at, "timezone": rec.timezone,
            "authorization_scope": rec.authorization_scope, "data_type": rec.data_type,
            "missing": rec.value is None,
        })
    return health.sync_observations(
        user["user_id"], clean, mode=payload.mode, require_connection=True
    )


@app.get("/v1/health/observations", response_model=C.HealthObservationListOut)
def health_observations(
    scope: str = Query(default="physical"),
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    """按搭子范围读取可访问观测；撤销后返回空列表。缺失记录也会列出并标记 data_kind=missing。"""
    scope = check_role(scope)
    today = store.user_today(user)
    start_s = start or (today - timedelta(days=6)).isoformat()
    end_s = end or today.isoformat()
    records = health.readable_observations(user["user_id"], scope, start_s, end_s)
    out = []
    for r in records:
        key = r["metric_key"]
        out.append({
            "day": r["day"], "metric_key": key,
            "label": health.METRIC_CATALOG.get(key, {}).get("label", key),
            "value": r.get("value"), "unit": r.get("unit") or "",
            "source": r["source"], "source_name": r.get("source_name"),
            "data_kind": r.get("data_kind") or "observed",
            "collected_at": r.get("collected_at"), "timezone": r.get("timezone"),
            "authorization_scope": r.get("authorization_scope"),
        })
    return {"items": out}


@app.get("/v1/health/sync-runs", response_model=C.HealthSyncRunListOut)
def health_sync_runs(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return {"items": health.list_sync_runs(user["user_id"])}


@app.post("/v1/health/data/delete", response_model=C.HealthDeleteOut)
def health_delete_data(
    payload: C.HealthDeleteIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, int]:
    """删除已同步数据（可指定指标/日期）。"""
    if payload.day:
        check_day(payload.day)
    deleted = health.delete_synced_data(
        user["user_id"], metric_key=payload.metric_key, day=payload.day
    )
    return {"deleted": deleted}


@app.get("/v1/health/exam-prompt", response_model=C.ExamPromptOut)
def health_exam_prompt(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """任务确认线索：健康指标只提醒，不据此断言完成/情绪/疾病；须用户确认后才可完成任务。"""
    return health.exam_completion_hint(
        user["user_id"], "psychological", store.user_today(user).isoformat()
    )


@app.get("/v1/topics")
def get_topics(
    interest: str | None = Query(default=None),
    role: str | None = Query(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    # 演示/示例话题带 demo=true；真实内容必须同时具备 source 与可访问 url。
    if role is not None:
        role = check_role(role)
    settings = store.get_topic_settings(user["user_id"])
    # 检索输入只取本人已授权的公开兴趣关键词（首次问答的 interests / research_topics），
    # 私聊正文、健康读数与账号密钥从不作为外部兴趣检索输入。
    if interest is None:
        profile = store.get_onboarding(user["user_id"]) or {}
        interest = "、".join((profile.get("interests") or []) + (profile.get("research_topics") or [])) or None
    items = []
    for item in store.list_topics_enriched(user["user_id"], interest, role):
        if not item["demo"] and (not item.get("source") or not item.get("url")):
            continue
        # 用户关闭外部兴趣请求后，不再展示外部来源候选，只保留示例/已缓存本地内容。
        if not settings["external_requests_enabled"] and not item["demo"]:
            continue
        # 推荐理由：按当前兴趣/搭子偏好给出可解释文字；没有命中也给出中性说明。
        if not item.get("reason"):
            matched = (interest and interest.strip() and any(
                k in " ".join(str(item.get(f, "")) for f in ("title", "summary", "topic", "source_name"))
                for k in interest.split("、") if k.strip()
            ))
            item["reason"] = (
                f"与你的兴趣“{interest}”相关" if matched
                else ("符合当前搭子的兴趣偏好" if role else "来自你关注的公开来源")
            )
        items.append(item)
    return {"items": items, "settings": settings, "interest_input": interest}


@app.get("/v1/topics/settings", response_model=C.TopicSettingsOut)
def get_topic_settings(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return store.get_topic_settings(user["user_id"])


@app.post("/v1/topics/settings", response_model=C.TopicSettingsOut)
def set_topic_settings(
    payload: C.TopicSettingsIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    return store.set_topic_settings(
        user["user_id"], payload.external_requests_enabled,
        None if payload.external_requests_enabled else "user_disabled",
    )


@app.get("/v1/room", response_model=C.RoomOut)
def get_room(user: dict[str, Any] = Depends(current_user)) -> dict[str, str]:
    return store.get_room(user["user_id"])


@app.put("/v1/room", response_model=C.RoomOut)
def put_room(payload: C.RoomOut, user: dict[str, Any] = Depends(current_user)) -> dict[str, str]:
    return store.set_room(user["user_id"], payload.physical_outfit, payload.psychological_outfit)


# ---------- 数据授权与上下文隔离 ----------

@app.get("/v1/context/diagnostic", response_model=C.ContextDiagnosticOut)
def context_diagnostic(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return ctx.diagnostic()


@app.post("/v1/shared-summaries", response_model=C.SharedSummaryOut)
def create_shared_summary(
    payload: C.SharedSummaryIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    title = payload.title.strip()
    body = payload.body.strip()
    if not title or not body:
        fail(400, "invalid_summary", "摘要标题与正文不能为空")
    return store.create_shared_summary(
        user["user_id"], payload.scope, title, body, list(payload.audiences)
    )


@app.get("/v1/shared-summaries")
def list_shared_summaries(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return {"items": store.list_shared_summaries(user["user_id"])}


@app.post("/v1/shared-summaries/{summary_id}/revoke", response_model=C.SharedSummaryOut)
def revoke_shared_summary(
    summary_id: str, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    result = store.revoke_shared_summary(user["user_id"], summary_id)
    if not result:
        fail(404, "not_found", "摘要不存在")
    result["authorizations"] = store.list_authorizations(user["user_id"], summary_id=summary_id)
    return result


@app.get("/v1/authorizations")
def list_authorizations(
    scope: str | None = Query(default=None),
    status: str | None = Query(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    if scope is not None:
        scope = check_role(scope)
    if status is not None and status not in ("active", "rejected", "revoked"):
        fail(400, "invalid_status", "status 只能是 active、rejected、revoked")
    return {"items": store.list_authorizations(user["user_id"], scope, status)}


@app.post("/v1/authorizations", response_model=C.AuthorizationOut)
def create_authorization(
    payload: C.AuthorizationIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    check_audience(payload.audience)
    try:
        return store.create_authorization(
            user["user_id"], payload.scope, payload.audience, payload.summary_id, payload.note
        )
    except LookupError:
        fail(404, "not_found", "摘要不存在或已停用")
    except ValueError:
        fail(400, "scope_mismatch", "授权范围与摘要范围不一致")


@app.post("/v1/authorizations/{auth_id}/reject", response_model=C.AuthorizationOut)
def reject_authorization(
    auth_id: str, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    result = store.reject_authorization(user["user_id"], auth_id)
    if not result:
        fail(404, "not_found", "授权不存在")
    return result


@app.delete("/v1/authorizations/{auth_id}", response_model=C.AuthorizationOut)
def revoke_authorization(
    auth_id: str, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    result = store.revoke_authorization(user["user_id"], auth_id)
    if not result:
        fail(404, "not_found", "授权不存在")
    return result


@app.get("/v1/retrieval-cache")
def retrieval_cache(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    with store.db() as conn:
        rows = conn.execute(
            "SELECT cache_key,scope,authorization_id,created_at FROM retrieval_cache "
            "WHERE user_id=? ORDER BY cache_key", (user["user_id"],)
        ).fetchall()
    return {"items": [dict(r) for r in rows], "count": len(rows)}


# ---------- 一次性提醒 ----------

@app.post("/v1/reminders", response_model=C.ReminderOut)
def create_reminder(
    payload: C.ReminderIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    task = store.get_task(user["user_id"], payload.task_id)
    if not task:
        fail(404, "not_found", "任务不存在")
    if not payload.consent:
        fail(400, "consent_required", "提醒必须获得用户明确同意")
    if payload.frequency not in FREQUENCIES:
        fail(400, "invalid_frequency", "frequency 只能是 once、daily、weekly")
    check_local_datetime(payload.trigger_at, "trigger_at", user["timezone"])
    reminder = store.create_reminder(
        user["user_id"], payload.task_id, payload.title.strip() or task["title"],
        payload.trigger_at, user["timezone"], True, payload.frequency, payload.note,
    )
    store.record_reminder_event(user["user_id"], reminder, "created", "用户同意后创建提醒")
    return store.get_reminder(user["user_id"], reminder["id"])  # type: ignore[return-value]


@app.get("/v1/reminders")
def list_reminders(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return {"items": store.list_reminders(user["user_id"])}


@app.get("/v1/reminders/{reminder_id}", response_model=C.ReminderOut)
def get_reminder(
    reminder_id: str, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    reminder = store.get_reminder(user["user_id"], reminder_id)
    if not reminder:
        fail(404, "not_found", "提醒不存在")
    events: list[dict[str, Any]] = []
    for item in store.list_reminders(user["user_id"]):
        if item["id"] == reminder_id:
            events = item["events"]
            break
    reminder["events"] = events
    return reminder


@app.post("/v1/reminders/{reminder_id}/close", response_model=C.ReminderOut)
def close_reminder(
    reminder_id: str, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    reminder = store.set_reminder_status(user["user_id"], reminder_id, "closed")
    if not reminder:
        fail(404, "not_found", "提醒不存在")
    store.record_reminder_event(user["user_id"], reminder, "closed", "用户关闭提醒")
    return store.get_reminder(user["user_id"], reminder_id)  # type: ignore[return-value]


@app.post("/v1/reminders/{reminder_id}/skip", response_model=C.ReminderOut)
def skip_reminder(
    reminder_id: str, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    reminder = store.set_reminder_status(user["user_id"], reminder_id, "skipped")
    if not reminder:
        fail(404, "not_found", "提醒不存在")
    store.record_reminder_event(user["user_id"], reminder, "skipped", "用户跳过本轮提醒")
    return store.get_reminder(user["user_id"], reminder_id)  # type: ignore[return-value]


@app.post("/v1/reminders/{reminder_id}/reschedule", response_model=C.ReminderOut)
def reschedule_reminder(
    reminder_id: str, payload: C.ReminderRescheduleIn,
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    check_local_datetime(payload.trigger_at, "trigger_at", user["timezone"])
    reminder = store.reschedule_reminder(user["user_id"], reminder_id, payload.trigger_at)
    if not reminder:
        fail(404, "not_found", "提醒不存在")
    store.record_reminder_event(
        user["user_id"], reminder, "rescheduled", f"改期至 {payload.trigger_at}"
    )
    return store.get_reminder(user["user_id"], reminder_id)  # type: ignore[return-value]


@app.post("/v1/reminders/{reminder_id}/frequency", response_model=C.ReminderOut)
def set_reminder_frequency(
    reminder_id: str, payload: C.ReminderFrequencyIn,
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    if payload.frequency not in FREQUENCIES:
        fail(400, "invalid_frequency", "frequency 只能是 once、daily、weekly")
    reminder = store.set_reminder_status(
        user["user_id"], reminder_id, "scheduled", bump_revision=True
    )
    if not reminder:
        fail(404, "not_found", "提醒不存在")
    with store.db() as conn:
        conn.execute(
            "UPDATE reminders SET frequency=? WHERE id=? AND user_id=?",
            (payload.frequency, reminder_id, user["user_id"]),
        )
    store.record_reminder_event(
        user["user_id"], reminder, "frequency_changed", f"频率改为 {payload.frequency}"
    )
    return store.get_reminder(user["user_id"], reminder_id)  # type: ignore[return-value]


# ---------- 记忆删除 / 回收站 ----------
# 路由统一：安卓端使用复数 /v1/memories*，后端内部历史上是单数 /v1/memory*。
# 两套路径指向同一处理函数，OpenAPI 中都会列出；App 只需认准 /v1/memories*。

@app.get("/v1/memories", response_model=list[C.MemoryItemOut])
@app.get("/v1/memory", response_model=list[C.MemoryItemOut], include_in_schema=False)
def list_memories(user: dict[str, Any] = Depends(current_user)) -> list[dict[str, Any]]:
    return store.list_memories(user["user_id"])


@app.post("/v1/memories", response_model=C.MemoryItemOut)
def create_memory(payload: C.MemoryCreateIn, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    text = payload.text.strip()
    if not text:
        fail(400, "empty_memory", "请填写记忆内容")
    item = store.create_diary(
        user_id=user["user_id"], kind="psychological", origin="user",
        title=text[:40], body=text, day=_today_of(user), status="confirmed",
        readonly=False, use_in_chat=False,
    )
    return {
        "kind": "diary", "ref_id": item["id"], "label": item["title"], "detail": item["body"],
        "source": "本人记录",
    }


@app.delete("/v1/memories", response_model=C.MemoryDeleteOut)
@app.delete("/v1/memory", response_model=C.MemoryDeleteOut, include_in_schema=False)
def delete_memory(
    payload: C.MemoryDeleteIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    check_memory_kind(payload.kind)
    result = store.delete_memory(
        user["user_id"], payload.kind, payload.ref_id, payload.label.strip() or payload.ref_id
    )
    if not result:
        fail(404, "not_found", "记忆不存在或已删除")
    return result


@app.get("/v1/memories/recycle")
@app.get("/v1/memory/recycle", include_in_schema=False)
def list_recycle(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return {"items": store.list_recycle(user["user_id"])}


@app.post("/v1/memories/recycle/{recycle_id}/restore", response_model=C.RestoreOut)
@app.post("/v1/memory/recycle/{recycle_id}/restore", response_model=C.RestoreOut, include_in_schema=False)
def restore_memory(
    recycle_id: str, payload: C.RestoreIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    state, item = store.restore_memory(user["user_id"], recycle_id, payload.authorization_id)
    if state == "not_found":
        fail(404, "not_found", "回收站条目不存在")
    messages = {
        "restored": "已恢复，检索缓存已清空",
        "authorization_required": "恢复前需重新授予授权",
        "expired": "已超过 30 天保留期，无法恢复",
    }
    result = {
        "id": recycle_id, "state": state,
        "message": messages[state],
        "action": "POST /v1/authorizations" if state == "authorization_required" else None,
    }
    return result


@app.post("/v1/memories/purge", response_model=C.PurgeOut)
@app.post("/v1/memory/purge", response_model=C.PurgeOut, include_in_schema=False)
def purge_memory(user: dict[str, Any] = Depends(current_user)) -> dict[str, int]:
    return {"purged": store.purge_expired_memory(user["user_id"])}


@app.get("/v1/hotspots/sources", response_model=list[C.HotspotSourceOut])
def hotspot_sources() -> list[dict[str, Any]]:
    """热点精选来源能力清单：可用平台 + 明确标注暂不支持的能力（不伪造数据）。"""
    return hotspots.sources_out()


# ---------- 话题候选与示例历史 ----------

@app.post("/v1/topics", response_model=C.TopicItem)
def add_topic(
    payload: C.TopicIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    title = payload.title.strip()
    if not title or not payload.summary.strip():
        fail(400, "invalid_topic", "话题标题与摘要不能为空")
    demo = payload.demo or payload.source == "news"
    if payload.source == "news" and demo and not title.startswith("【示例新闻】"):
        title = f"【示例新闻】{title}"
    if not demo and not payload.url:
        fail(400, "original_link_required", "候选话题必须保留原链接")
    if payload.source == "github" and payload.url and not payload.url.startswith("https://github.com/"):
        fail(400, "invalid_original_link", "GitHub 候选必须保留 github.com 原链接")
    return store.add_topic_enriched(
        payload.id, title, payload.summary, payload.source, payload.source_name,
        payload.url, payload.published_at, demo,
        topic=payload.topic, source_status=payload.source_status,
        reason=payload.reason, external_id=payload.external_id,
        fetched_at=payload.fetched_at or (clock.now_iso() if not demo else None),
    )


@app.post("/v1/topics/{topic_id}/not-interested")
def not_interested_topic(
    topic_id: str, user: dict[str, Any] = Depends(current_user)
) -> dict[str, str]:
    store.mark_topic_feedback(user["user_id"], topic_id, "not_interested")
    return {"topic_id": topic_id, "feedback": "not_interested"}


@app.post("/v1/topics/{topic_id}/interest", response_model=C.TopicInterestOut)
def toggle_topic_interest(
    topic_id: str, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    """安卓 toggleTopicInterest 调用：切换感兴趣状态，与 /not-interested 语义一致。"""
    interested = store.toggle_topic_interest(user["user_id"], topic_id)
    return {"topic_id": topic_id, "interested": interested}


@app.post("/v1/examples/seed", response_model=C.ExampleSeedOut)
def seed_examples(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """用明确标记的示例历史复核上一月、上一年和年度足迹。"""
    today = store.user_today(user)
    first_this_month = today.replace(day=1)
    previous_month = (first_this_month - timedelta(days=1)).replace(day=15)
    previous_year = date(today.year - 1, 6, 15)
    days: list[str] = []
    for day, title, tag in (
        (previous_month, "【示例历史】上月读完一本书", "book"),
        (previous_year, "【示例历史】去年认识一位朋友", "people"),
    ):
        day_s = day.isoformat()
        store.create_diary(
            user_id=user["user_id"], kind="psychological", origin="user", role=None,
            title=title, body=f"示例历史条目：{title}（不参与真实统计）",
            day=day_s, status="confirmed", readonly=False, use_in_chat=False,
            archive_tag=tag, is_example=True,
        )
        days.append(day_s)
    return {"seeded": len(days), "days": days}


# ============================================================================
# 第六轮新增：断点人生书 / 语音桥接 / 热点与小家 / 安卓兼容别名
# ============================================================================

def _book_job_out(user_id: str, role: str, job: dict[str, Any] | None, notice: str | None = None) -> dict[str, Any]:
    if not job:
        return {
            "book_id": None, "role": role, "owner_user_id": user_id, "status": "empty",
            "next_age": 1, "total_chars": 0, "target_chars": 0, "max_age": 0,
            "chapters": [], "model_version": None, "provider": None,
            "verified_date": None, "notice": notice,
        }
    return {
        "book_id": job["book_id"], "role": job["role"],
        "owner_user_id": job.get("owner_user_id", user_id),
        "status": job["status"], "next_age": job["next_age"],
        "total_chars": job["total_chars"], "target_chars": job["target_chars"],
        "max_age": job["max_age"], "chapters": job["chapters"],
        "model_version": job.get("model_version"), "provider": job.get("provider"),
        "verified_date": job.get("verified_date"), "notice": notice,
    }


@app.post("/v1/companions/{role}/book/start", response_model=C.BookJobOut)
def start_book(
    role: str, payload: C.BookJobIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    role = check_role(role)
    user_id = user["user_id"]
    companion = store.get_companion(user_id, role) or {}
    config = store.provider_configs(user_id).get(role, {})
    live_requested = bool(config.get("api_key"))
    fingerprint = "|".join([
        role, str(companion.get("name", "")), str(companion.get("age", "")),
        str(payload.max_age), str(payload.target_chars),
        ",".join(companion.get("keywords", [])),
        "live" if live_requested else "mock",
    ])
    existing = store.get_book_job(user_id, role)
    # 幂等：同一账户+搭子+参数重复 start 返回同一任务，不重复生成正文。
    if existing and existing.get("request_fingerprint") == fingerprint:
        return _book_job_out(user_id, role, existing)
    request: dict[str, Any] = {
        "role": role,
        "owner_user_id": user_id,
        "name": companion.get("name", "搭子"),
        "age": companion.get("age", 24),
        "keywords": character_keywords(companion),
        "max_age": payload.max_age,
        "target_chars": payload.target_chars,
        "retry_on_failure": payload.retry_on_failure,
    }
    if live_requested:
        request["provider_config"] = config
    result = companion_client.book_start(request)
    if live_requested and result.get("mode_used") != "live":
        fail(503, "book_service_unavailable", "真实模型暂不可用，稍后重试生成人生书")
    returned_owner = result.get("owner_user_id")
    if returned_owner not in (None, user_id):
        fail(409, "book_owner_mismatch", "人生书归属与当前账户不一致，已拒绝写入")
    mode_used = result.get("mode_used", "mock")
    chapters = [
        {
            "age": int(c.get("age", 0)), "title": str(c.get("title", "")),
            "summary": str(c.get("summary", "")),
            "status": str(c.get("status", "pending")), "chars": int(c.get("chars", 0)),
        }
        for c in result.get("chapters", [])
    ]
    job = store.upsert_book_job(
        user_id, role,
        book_id=str(result.get("book_id") or f"book-{role}-{payload.max_age}"),
        status=str(result.get("status", "draft")),
        next_age=int(result.get("next_age", 1)),
        total_chars=int(result.get("total_chars", 0)),
        target_chars=payload.target_chars, max_age=payload.max_age,
        chapters=chapters, fingerprint=fingerprint,
        model_version=COMPANION_SERVICE_VERSION if mode_used == "live" else "mock-local",
        provider=COMPANION_SERVICE_PROVIDER if mode_used == "live" else "mock-local",
        verified_date=clock.local_date("Asia/Shanghai").isoformat(),
    )
    return _book_job_out(user_id, role, job, result.get("notice"))


@app.get("/v1/companions/{role}/book/progress", response_model=C.BookJobOut)
def book_progress(role: str, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    role = check_role(role)
    return _book_job_out(user["user_id"], role, store.get_book_job(user["user_id"], role))


@app.post("/v1/companions/{role}/book/continue", response_model=C.BookJobOut)
def continue_book(
    role: str, payload: C.BookContinueIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    role = check_role(role)
    user_id = user["user_id"]
    job = store.get_book_job(user_id, role)
    if not job:
        fail(409, "book_not_started", "请先调用 /book/start 启动断点人生书")
    config = store.provider_configs(user_id).get(role, {})
    request: dict[str, Any] = {
        "book_id": job["book_id"], "max_chapters": payload.max_chapters,
        "retry_on_failure": payload.retry_on_failure, "role": role,
        "owner_user_id": user_id,
    }
    local_mock = job["book_id"].startswith("mockbook-")
    if config.get("api_key") and not local_mock:
        request["provider_config"] = config
    result = ({"mode_used": "mock"} if local_mock else companion_client.book_continue(request))
    if not local_mock and result.get("book_id") != job["book_id"]:
        fail(503, "book_service_unavailable", "人生书暂无法续写，已保留当前进度")
    if result.get("owner_user_id") not in (None, user_id):
        fail(409, "book_owner_mismatch", "人生书归属与当前账户不一致，已拒绝写入")
    if job.get("provider") != "mock-local" and result.get("mode_used") != "live":
        fail(503, "book_service_unavailable", "真实模型暂不可用，已保留当前进度")
    chapters = [
        {
            "age": int(c.get("age", 0)), "title": str(c.get("title", "")),
            "summary": str(c.get("summary", "")),
            "status": str(c.get("status", "pending")), "chars": int(c.get("chars", 0)),
        }
        for c in result.get("chapters", job["chapters"])
    ]
    next_age = int(result.get("next_age", job["next_age"]))
    total_chars = int(result.get("total_chars", job["total_chars"]))
    status = str(result.get("status", job["status"]))
    # Mock 降级是无状态的替身，每次重建初始 state。为让"继续生成"在演示路径上
    # 真实推进断点，按业务已持久化的 job 推进（真实模型路径不受影响）。
    if local_mock and job.get("target_chars") and job.get("max_age"):
        start_age = int(job.get("next_age", 1))
        end_age = min(start_age + int(payload.max_chapters) - 1, int(job["max_age"]))
        per_age = int(job["target_chars"]) // int(job["max_age"])
        for ch in chapters:
            if int(ch.get("age", 0)) <= end_age:
                ch["status"] = "done"
                ch["chars"] = per_age
        next_age = min(start_age + int(payload.max_chapters), int(job["max_age"]) + 1)
        total_chars = min(end_age * per_age, int(job["target_chars"]))
        status = "ready" if next_age > int(job["max_age"]) else "generating"
        result["notice"] = (str(result.get("notice") or "") +
                            "；断点按本地替身推进，正文未生成（无真实模型）。").strip("；")
    updated = store.upsert_book_job(
        user_id, role,
        book_id=str(result.get("book_id", job["book_id"])),
        status=status,
        next_age=next_age,
        total_chars=total_chars,
        target_chars=job["target_chars"], max_age=job["max_age"],
        chapters=chapters, fingerprint=job.get("request_fingerprint", ""),
        model_version=job.get("model_version"), provider=job.get("provider"),
        verified_date=job.get("verified_date"),
    )
    return _book_job_out(user_id, role, updated, result.get("notice"))


@app.post("/v1/meals/analyze", response_model=C.MealAnalyzeOut)
def analyze_meal(
    payload: C.MealAnalyzeIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    """第九轮 R9-04：餐照先给食材候选与可解释依据，份量由用户补充后再给估算范围。

    只返回分析元信息，不落库、不进入聊天；真实照片仅在模型侧处理。
    mock/示例结果显式标记 example，区分模拟、真实识别与用户填写。
    """
    validate_image(payload.image_base64, payload.image_mime)
    user_id = user["user_id"]
    config = store.provider_configs(user_id).get(payload.role, {})
    local = meals.identify(payload.image_base64)
    if local:
        return local
    result = companion_client.vision({
        "image_base64": payload.image_base64,
        "image_mime": payload.image_mime,
        "text": payload.text,
        "provider_config": config if config.get("api_key") else None,
    })
    note = str(result.get("note") or "")
    ingredients = [str(x) for x in (result.get("ingredients") or [])]
    mode_used = "live" if result.get("mode_used") == "live" else "mock"
    # 示例判定：mock 模式，或 note 明示示例/未验证；真实模型识别不带这些标记。
    example = mode_used == "mock" or any(k in note for k in ("示例", "未验证", "mock"))
    return {
        "ingredients": ingredients,
        "portion": result.get("portion") if isinstance(result.get("portion"), str) else None,
        "portion_known": bool(result.get("portion_known", False)),
        "estimate_range_kcal": (
            result.get("estimate_range_kcal") if isinstance(result.get("estimate_range_kcal"), str) else None
        ),
        "note": note,
        "mode_used": mode_used,
        "example": example,
    }


@app.get("/v1/voice/synthesize", include_in_schema=False)
def synthesize_get_guard():
    fail(405, "method_not_allowed", "请使用 POST /v1/voice/synthesize")


@app.post("/v1/voice/synthesize", response_model=C.SynthesizeOut)
def synthesize_voice(
    payload: C.SynthesizeIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    role = check_role(payload.role)
    text = payload.text.strip()
    if not text:
        fail(400, "empty_text", "播报文本不能为空")
    config = store.provider_configs(user["user_id"]).get(role, {})
    result = companion_client.synthesize({
        "text": text, "role": role, "voice": payload.voice or "zh-CN",
        "provider_config": config if config.get("api_key") else None,
    })
    return {
        "audio_base64": result.get("audio_base64"),
        "audio_mime": str(result.get("audio_mime") or "audio/mpeg"),
        "mode_used": "live" if result.get("mode_used") == "live" else "mock",
        "note": str(result.get("note") or ""),
    }


@app.post("/v1/voice/transcript/confirm", response_model=C.TranscriptConfirmOut)
@story_lock
def confirm_transcript(payload: C.TranscriptConfirmIn, user: dict[str, Any] = Depends(current_user)):
    uid = user["user_id"]
    transcript = store.get_voice_transcript(uid, payload.transcript_id)
    if not transcript:
        fail(404, "transcript_not_found", "转写草稿不存在")
    key = f"voice:{payload.transcript_id}:{payload.mode}:{payload.request_id}"
    result = store.get_turn_response(uid, key)
    if result is None:
        if transcript["confirmed"]:
            fail(409, "transcript_already_confirmed", "该转写草稿已确认")
        text = (payload.edited_text or "").strip() or store.confirmed_edited_text(transcript)
        if not text:
            fail(400, "empty_transcript", "转写稿为空")
        result = chat_turn(payload.mode, C.ChatTurnIn(request_id=key, text=text), user)
        store.mark_transcript_confirmed(uid, payload.transcript_id, payload.mode, edited_text=text)
    return {**result, "state":"confirmed", "message":result["messages"][0]}


@app.get("/v1/room/watch", response_model=C.WatchRoomOut)
def watch_room(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return store.watch_room_state(user["user_id"])


@app.get("/health")
def health_alias() -> dict[str, str]:
    """安卓 ApiRepository.ping() 使用 /health，与 /healthz 等价。"""
    return {"status": "ok"}


@app.post("/v1/tasks/{task_id}", response_model=C.Task)
def reschedule_task(
    task_id: str, payload: C.RescheduleTaskIn, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    task = store.get_task(user["user_id"], task_id)
    if not task:
        fail(404, "not_found", "任务不存在")
    check_day(payload.due_date, "due_date")
    with store.db() as conn:
        conn.execute(
            "UPDATE tasks SET due_date=? WHERE id=? AND user_id=?",
            (payload.due_date, task_id, user["user_id"]),
        )
        store.bump_version(user["user_id"], conn)
    return store.get_task(user["user_id"], task_id)  # type: ignore[return-value]


@app.post("/v1/reminders/{reminder_id}/resume", response_model=C.ResumeReminderOut)
def resume_reminder(
    reminder_id: str, user: dict[str, Any] = Depends(current_user)
) -> dict[str, Any]:
    reminder = store.set_reminder_status(
        user["user_id"], reminder_id, "scheduled", bump_revision=True
    )
    if not reminder:
        fail(404, "not_found", "提醒不存在")
    store.record_reminder_event(user["user_id"], reminder, "resumed", "用户恢复提醒")
    events: list[dict[str, Any]] = []
    for item in store.list_reminders(user["user_id"]):
        if item["id"] == reminder_id:
            events = item["events"]
            break
    return {
        "id": reminder_id, "status": "scheduled", "events": events,
    }
