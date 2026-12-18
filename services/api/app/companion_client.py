"""模型服务调用与无模型时的可演示替代实现。

默认不发网络请求：MORI_COMPANION_URL 未配置时完全使用本地 mock。
配置后调用内网 8001 的 /internal/v1/*；连接失败时降级为 mock 并在响应里说明原因。
密钥只从进程内存读取后随请求发给模型服务，不写日志、不写返回值。
"""

from __future__ import annotations

import os
from typing import Any

import httpx

def _mock_mood(text: str) -> str:
    """mock 的虚构角色动画标签：neutral / happy / angry，不代表对用户的情绪判断。"""
    if any(word in text for word in ("生气", "愤怒", "烦", "焦虑")):
        return "angry"
    if any(word in text for word in ("完成", "开心", "高兴", "谢谢", "不错")):
        return "happy"
    return "neutral"


DEFAULT_TOPIC_TEXT = {
    "wellbeing": "我们先聊聊今天身体的感觉吧，不必回答不想回答的问题。",
    "news": "我从今天的公开话题里挑一条，我们一起看看它和你的兴趣有什么关系。",
    "fiction": "那我们从虚构故事开始：两位搭子会怎样描写今天？",
}


def _url() -> str | None:
    return (os.getenv("MORI_COMPANION_URL") or "").strip().rstrip("/") or None


def _timeout() -> float:
    try:
        return float(os.getenv("MORI_COMPANION_TIMEOUT", "55"))
    except ValueError:
        return 55.0


def _post(path: str, payload: dict[str, Any]) -> httpx.Response:
    base = _url()
    if not base:
        raise RuntimeError("companion url not configured")
    return httpx.post(f"{base}{path}", json=payload, timeout=_timeout())


def mock_turn(payload: dict[str, Any]) -> dict[str, Any]:
    """本地确定性 mock，不需要任何模型或密钥。"""
    mode = payload.get("mode", "physical")
    personas = payload.get("personas") or []
    names = {p.get("role"): p.get("name", "搭子") for p in personas}
    text = (payload.get("text") or "").strip()
    topic = payload.get("topic")
    topic_candidates = payload.get("context", {}).get("topic_candidates") or []
    topic_title = next((t.get("title") for t in topic_candidates if t.get("id") == f"topic_demo_{topic}"), None)
    has_image = bool(payload.get("image_base64"))
    has_audio = bool(payload.get("audio_base64"))

    messages: list[dict[str, Any]] = []
    if mode == "watch":
        subject = topic_title or topic or "今天的身心近况"
        messages.append({
            "speaker": "physical",
            "text": f"[{subject}] {DEFAULT_TOPIC_TEXT.get(topic, DEFAULT_TOPIC_TEXT['wellbeing'])} 我先说一句，{names.get('physical', '阿衡')} 在听。",
            "mood": "neutral",
        })
        messages.append({
            "speaker": "psychological",
            "text": f"接着 {names.get('psychological', '小栖')} 的角度：如果愿意，可以用一句话说说你现在注意到的事情。",
            "mood": "happy",
        })
    elif mode == "group":
        messages.append({
            "speaker": "physical",
            "text": f"{names.get('physical', '阿衡')}：我这边先确认，身体感受不需要精确，描述一下就好。",
            "mood": "neutral",
        })
        messages.append({
            "speaker": "psychological",
            "text": f"{names.get('psychological', '小栖')}：我记下你刚才说的：{(text or ('发来一张图片' if has_image else '今天先打个招呼'))[:60]}",
            "mood": _mock_mood(text),
        })
    else:
        name = names.get(mode, "阿衡" if mode == "physical" else "小栖")
        if has_audio and not text:
            reply = (
                f"{name}：录音这一轮我收到了（音频交给模型侧估算，业务层不保存原始音频）。"
                "你可以再说一句想聊的内容。"
            )
        elif has_image and not text:
            reply = f"{name}：图片这一轮我看过了（仅本次处理，不会长期保存）。你可以补充一句想聊的内容。"
        elif text:
            reply = f"{name}：我听到你说「{text[:80]}」。不用急着给结论，我们先把它放轻一点。"
        else:
            reply = f"{name}：我在。今天想从哪里开始？"
        messages.append({"speaker": mode, "text": reply, "mood": _mock_mood(text)})

    diary_suggestions: list[dict[str, Any]] = []
    if mode in ("physical", "group", "watch"):
        diary_suggestions.append({
            "kind": "physical",
            "title": "今日身体观察",
            "body": (text or "本轮以图片或主题开始，身体感受待补充。")[:300],
        })
    if mode in ("psychological", "group", "watch"):
        diary_suggestions.append({
            "kind": "psychological",
            "title": "今日心情记录",
            "body": (text or "本轮未写正文，情绪变化待补充。")[:300],
        })
    if mode in ("group", "watch"):
        # 第 08 轮 / R9-09：一轮互动为两位搭子各形成一条独立的 AI 虚构日记。
        # 每条角色归属明确、只读，永不进入任何模型上下文；只描述角色侧参与，
        # 不复制用户原文或授权健康事实（与模型端 _build_watch_payload 对齐）。
        for role, display in (("physical", names.get("physical", "阿衡")),
                              ("psychological", names.get("psychological", "小栖"))):
            own = next((m for m in messages if m.get("speaker") == role), None)
            own_line = (own or {}).get("text", "")
            # 只保留角色自己那句话的虚构侧写，不引入对方或用户正文。
            diary_suggestions.append({
                "kind": "ai",
                "role": role,
                "title": f"{display}的旁观日记（AI 虚构·只读）",
                "body": (
                    f"角色：{display}（虚构）。话题：{topic or '今天的身心近况'}。\n"
                    f"本轮角色侧记：{own_line[:120]}\n"
                    "仅供展示，不参与统计或共享，不含你的私聊原文或健康记录。"
                ),
            })

    goal_suggestions: list[dict[str, Any]] = []
    if mode in ("physical", "group"):
        goal_suggestions.append({
            "scope": "physical", "horizon": "short",
            "title": "晚饭后散步 20 分钟", "due_date": None,
        })
    if mode in ("psychological", "group"):
        goal_suggestions.append({
            "scope": "psychological", "horizon": "short",
            "title": "写下三件今天让我安心的小事", "due_date": None,
        })

    return {
        "messages": messages,
        "diary_suggestions": diary_suggestions,
        "goal_suggestions": goal_suggestions,
        "mode_used": "mock",
    }


def mock_book(payload: dict[str, Any]) -> dict[str, Any]:
    role = payload.get("role", "physical")
    name = payload.get("name", "搭子")
    max_age = int(payload.get("max_age", 18))
    # 项目书：从 1 岁到设定年龄的完整人生年表。
    ages = list(range(1, max_age + 1))
    chapters = []
    for age in ages:
        chapters.append({
            "age": age,
            "title": f"{age}岁：和{name}一起记住的一天",
            "summary": "演示年表：只在角色故事中使用，不引用任何真实个人信息。",
        })
    return {"role": role, "status": "ready", "chapters": chapters, "mode_used": "mock"}


def mock_summary(payload: dict[str, Any]) -> dict[str, Any]:
    kind = payload.get("kind", "diary")
    facts = payload.get("facts") or []
    notes = payload.get("notes") or []
    parts = [str(f.get("label", "")) for f in facts if isinstance(f, dict)]
    parts.extend(str(n) for n in notes)
    joined = "、".join(p for p in parts if p)[:200] or "暂无记录"
    return {
        "title": f"{kind} 摘要（mock）",
        "body": f"只根据本次输入总结：{joined}。",
        "mode_used": "mock",
    }


def mock_model_test(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "role": payload.get("role", "physical"),
        "model_status": "ok",
        "message": "mock 探针成功，未发送任何个人信息。",
        "mode_used": "mock",
    }


def turn(payload: dict[str, Any]) -> dict[str, Any]:
    if not _url():
        return mock_turn(payload)
    context = payload.get("context", {})
    memories = context.get("approved_memory", [])
    model_context = {
        **context,
        "approved_memory": [
            item["body"][:300] if isinstance(item, dict) else item[:300]
            for item in memories[:50]
        ],
    }
    try:
        response = _post("/internal/v1/turn", {**payload, "context": model_context})
        response.raise_for_status()
        data = response.json()
        data.setdefault("mode_used", "live")
        return data
    except Exception as exc:  # 网络错误、非 2xx、坏 JSON 一律降级
        result = mock_turn(payload)
        result["notice"] = f"上游模型服务不可用，已降级为 mock（{type(exc).__name__}）。"
        return result


def book(payload: dict[str, Any]) -> dict[str, Any]:
    if not _url():
        return mock_book(payload)
    try:
        response = _post("/internal/v1/book", payload)
        response.raise_for_status()
        data = response.json()
        data.setdefault("mode_used", "live")
        return data
    except Exception as exc:
        result = mock_book(payload)
        result["notice"] = f"上游模型服务不可用，已降级为 mock（{type(exc).__name__}）。"
        return result


def summary(payload: dict[str, Any]) -> dict[str, Any]:
    if not _url():
        return mock_summary(payload)
    try:
        response = _post("/internal/v1/summary", payload)
        response.raise_for_status()
        data = response.json()
        data.setdefault("mode_used", "live")
        return data
    except Exception:
        return mock_summary(payload)


def journal(payload: dict[str, Any]) -> dict[str, Any]:
    config = payload.get("provider_config") or {}
    if not _url() and config.get("provider_id", "mock") == "mock":
        return {
            "summary": "\n".join(payload["notes"])[:2000], "feelings": "", "todos": [],
            "companion_message": "这些是你刚才分享的事情。等你想聊时，我还在。", "mode_used": "mock",
        }
    try:
        response = _post("/internal/v1/journal", payload)
        response.raise_for_status()
        result = response.json()
        if config.get("provider_id") == "deepseek" and result.get("mode_used") != "live":
            raise RuntimeError("live journal required")
        return result
    except (httpx.HTTPError, ValueError) as exc:
        raise RuntimeError("journal provider unavailable") from exc


def model_test(payload: dict[str, Any]) -> dict[str, Any]:
    if not _url():
        return mock_model_test(payload)
    if not payload.get("provider_config"):
        payload = {**payload, "provider_config": {"provider_id": "mock", "model": "mock"}}
    try:
        response = _post("/internal/v1/model/test", payload)
        response.raise_for_status()
        data = response.json()
        data.setdefault("mode_used", "live")
        return data
    except Exception as exc:
        return {
            "role": payload.get("role", "physical"),
            "model_status": "offline",
            "message": f"上游未连或返回错误（{type(exc).__name__}），未发送个人信息；当前可继续使用 mock。",
            "mode_used": "mock",
        }


def peer_version() -> str | None:
    base_url = _url()
    if not base_url:
        return None
    try:
        with httpx.Client(timeout=_timeout(), trust_env=False) as client:
            response = client.get(f"{base_url}/internal/v1/version")
            if response.status_code == 404:
                response = client.get(f"{base_url}/version")
            response.raise_for_status()
            return str(response.json().get("version") or "") or None
    except (httpx.HTTPError, ValueError):
        return None


def transcribe(payload: dict[str, Any]) -> dict[str, Any]:
    if not _url():
        return {"text": "【示例转写】我想记录刚才的感受。", "mode_used": "mock", "draft": True}
    response = _post("/internal/v1/transcribe", payload)
    response.raise_for_status()
    data = response.json()
    if data.get("mode_used") == "mock":
        data["text"] = "【示例转写】" + (data.get("text") or "我想记录刚才的感受。")
    return data


# ---------- 第六轮：断点人生书 / 语音播报桥接 ----------

def _mock_book_state(payload: dict[str, Any]) -> dict[str, Any]:
    """8001 不可用时的确定性断点书替身：逐龄摘要、断点 next_age，正文不返回给 App。"""
    role = payload.get("role", "physical")
    name = payload.get("name", "搭子")
    max_age = int(payload.get("max_age", 18))
    target_chars = int(payload.get("target_chars", 60000))
    chapters = [
        {
            "age": age, "title": f"{age}岁：和{name}一起记住的一天",
            "summary": "本地 mock 逐龄摘要，未使用任何真实个人信息。",
            "status": "pending", "chars": 0,
        }
        for age in range(1, max_age + 1)
    ]
    # Owner must be part of the mock id too: two accounts with an identical
    # persona must never share a book even on the offline/mock path.
    owner = str(payload.get("owner_user_id") or "")
    return {
        "book_id": f"mockbook-{owner}-{role}-{max_age}-{target_chars}",
        "owner_user_id": owner or None,
        "role": role, "status": "draft", "next_age": 1,
        "total_chars": 0, "target_chars": target_chars,
        "chapters": chapters, "mode_used": "mock",
    }


# 离线兜底：按用户所选动物与森屿岛四区生成，保持与模型端同样的成长逻辑。
_ISLAND_THEMES: dict[str, tuple[str, ...]] = {
    "晴芽原野": ("搭上清晨的第一班风车班车", "在花田小径认错路", "被误会成只会逞强的家伙",
                 "替晚到的伙伴留下一朵花", "把训练节奏写进风车告示板"),
    "松果森林": ("带着一页旧笔记走进林间", "把没说出口的话写成蘑菇信", "被误以为不合群",
                 "为安静的伙伴留一张长椅", "学会把大问题拆成小问题"),
    "泡泡水湾": ("沿着荷叶渡口数水泡", "把午后的烦躁放进泡泡里", "被笑话总在找吃的",
                 "给迷路的小家伙指一条浅水路", "把一小份快乐分给同伴"),
    "星眠山谷": ("在月亮坡点亮第一盏灯", "把今天的担心折进星纸", "被以为只会睡觉",
                 "陪晚归的伙伴走完灯串", "把晚安留给自己也留给别人"),
}
_ISLAND_PLANTS = (
    ("exercise_done", "晴芽原野", "花朵"),
    ("mood_recorded", "松果森林", "蘑菇"),
    ("water_done", "泡泡水湾", "荷花"),
    ("sleep_done", "星眠山谷", "星星"),
)


def _island_change_line(signals: dict[str, Any]) -> str:
    changed = [f"{region}长出了新的{plant}" for key, region, plant in _ISLAND_PLANTS if signals.get(key)]
    if not changed:
        return "今天四区保持原样，没有植物枯萎，也没有谁被责怪。"
    return "；".join(changed) + "。森愿树也安静地长了一点点。"


def mock_life_diary(payload: dict[str, Any]) -> dict[str, Any]:
    """Deterministic offline stand-in; clearly marked as template, never as live model text."""
    day_index = max(0, int(payload.get("day_index", 0)))
    life_day = day_index + 1
    role = payload.get("role", "physical")
    animal = payload.get("animal") or {}
    name = str(animal.get("name_cn") or payload.get("name") or "搭子")
    species = str(animal.get("species") or ("狐狸" if role == "physical" else "猫头鹰"))
    region = str(animal.get("region") or "晴芽原野")
    personality = str(animal.get("personality") or "正在学习照顾自己的小动物")
    # No fixed daily theme: the offline stand-in stays neutral and non-dramatic.
    signals = payload.get("island_signals") or {}
    change_line = _island_change_line(signals)
    title = f"第 {life_day} 天的一件小事"
    return {
        "role": role,
        "day": payload.get("day", ""),
        "day_index": day_index,
        "title": title,
        "summary": f"第 {life_day} 天，{name}在森屿岛{region}记下了一件小事。",
        "text": (
            f"这是{name}在森屿岛的第 {life_day} 天。作为{species}，他/她带着「{personality}」"
            f"的性子在{region}写下日记。今天遇到一件普通的小事，他/她认真记下来。"
            f"{change_line}傍晚他/她给明天留了一个很小的打算。"
            "内容属于原创虚构成长线，不对应真实人物、影视角色或用户记录。"
        ),
        "source": "template",
        "mode_used": "mock",
        "model_used": None,
    }


def life_diary(payload: dict[str, Any]) -> dict[str, Any]:
    if not _url():
        return mock_life_diary(payload)
    try:
        response = _post("/internal/v1/life-diary", payload)
        response.raise_for_status()
        data = response.json()
        data.setdefault("mode_used", "live")
        return data
    except Exception as exc:
        result = mock_life_diary(payload)
        result["notice"] = f"上游模型服务不可用，成长日记使用本地模板（{type(exc).__name__}）。"
        return result


def book_start(payload: dict[str, Any]) -> dict[str, Any]:
    if not _url():
        return _mock_book_state(payload)
    try:
        response = _post("/internal/v1/book/start", payload)
        response.raise_for_status()
        data = response.json()
        data.setdefault("mode_used", "live")
        return data
    except Exception as exc:  # 上游不可用 -> mock 降级，不假装 live
        result = _mock_book_state(payload)
        result["mode_used"] = "mock"
        result["notice"] = f"上游模型服务不可用，人生书本地 mock 生成（{type(exc).__name__}）。"
        return result


def book_continue(payload: dict[str, Any]) -> dict[str, Any]:
    if not _url():
        return _mock_book_state(payload)
    try:
        response = _post("/internal/v1/book/generate", payload)
        response.raise_for_status()
        data = response.json()
        data.setdefault("mode_used", "live")
        return data
    except Exception as exc:
        result = _mock_book_state(payload)
        result["mode_used"] = "mock"
        result["notice"] = f"上游模型服务不可用，续写本地 mock（{type(exc).__name__}）。"
        return result


def vision(payload: dict[str, Any]) -> dict[str, Any]:
    """第九轮 R9-04：餐照食材候选分析桥接。

    无 8001 时用确定性示例替身：给出标注为示例的食材候选，份量未知、不臆测热量，
    由用户补充份量后再次调用得到可解释范围。上游不可用如实降级并给出说明。
    """
    text = (payload.get("text") or "").strip()
    if not _url():
        return {
            "ingredients": ["米饭（示例候选）", "青菜（示例候选）"],
            "portion": None,
            "portion_known": False,
            "estimate_range_kcal": None,
            "note": "本地 mock：食材候选为示例，不识别真实照片、不臆测份量与热量；请补充份量后重新分析。",
            "mode_used": "mock",
        }
    try:
        response = _post("/internal/v1/vision/analyze", payload)
        response.raise_for_status()
        data = response.json()
        data.setdefault("mode_used", "live")
        return data
    except Exception as exc:
        return {
            "ingredients": [],
            "portion": None,
            "portion_known": False,
            "estimate_range_kcal": None,
            "note": f"图像识别服务不可用，已降级（{type(exc).__name__}）：未识别任何食材，可手动填写后重试。",
            "mode_used": "mock",
        }


def synthesize(payload: dict[str, Any]) -> dict[str, Any]:
    text = (payload.get("text") or "").strip()
    if not _url():
        return {
            "audio_base64": None, "audio_mime": "audio/mpeg", "mode_used": "mock",
            "note": f"本地 mock：普通话播报未生成音频（{len(text)} 字）。配置 8001 后可复验实际发声。",
        }
    try:
        response = _post("/internal/v1/synthesize", payload)
        response.raise_for_status()
        data = response.json()
        data.setdefault("mode_used", "live")
        return data
    except Exception as exc:
        return {
            "audio_base64": None, "audio_mime": "audio/mpeg", "mode_used": "mock",
            "note": f"上游不可用，播报降级 mock（{type(exc).__name__}）：未生成音频。",
        }
