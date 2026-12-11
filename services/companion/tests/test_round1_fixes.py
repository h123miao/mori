"""Round-1 fix regression tests (all offline / deterministic)."""

from __future__ import annotations

import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import generation
from app.generation import (
    _classify_usecase,
    _live_user_prompt,
    _pick_topic,
    _retrieve_memory,
    _validate_messages,
    analyze_image,
    generate_turn,
    rank_topics,
    synthesize_speech,
    transcribe_audio,
)
from app.models import (
    BookGenerateRequest,
    BookStartRequest,
    ChatMode,
    Fact,
    MemoryItem,
    MemoryScope,
    ProviderConfig,
    Role,
    SourceType,
    Topic,
    TopicCandidate,
    TranscribeRequest,
    Usecase,
    VisionAnalyzeRequest,
    SynthesizeRequest,
)
from app.providers import OpenAICompatibleProvider
from tests.conftest import make_turn, single_persona

DEEPSEEK = {"provider_id": "deepseek", "model": "deepseek-v4-flash", "api_key": "sk-test-a"}
DOUBAO = {"provider_id": "doubao", "model": "doubao-seed-2-1-pro-260915", "api_key": "sk-test-b"}


class _FakeResp:
    def __init__(self, status_code=200, data=None, content: bytes = b""):
        self.status_code = status_code
        self._data = data if data is not None else {}
        self.content = content
    def json(self):
        return self._data


class _CaptureClient:
    last_body: dict = {}
    last_url: str = ""
    last_kwargs: dict = {}
    speaker: str = "physical"
    content: str | None = None

    def __init__(self, **_kwargs): pass
    def __enter__(self): return self
    def __exit__(self, *_args): return False

    def post(self, url, **kwargs):
        _CaptureClient.last_url = url
        _CaptureClient.last_body = kwargs.get("json", {}) or {}
        _CaptureClient.last_kwargs = kwargs
        messages = _CaptureClient.last_body.get("messages", [])
        user_prompt = messages[1]["content"] if len(messages) > 1 else ""
        speaker = _CaptureClient.speaker
        if "speaker=psychological" in str(user_prompt):
            speaker = "psychological"
        content = _CaptureClient.content or json.dumps({
            "messages": [{"speaker": speaker, "text": "实时回复", "mood": "neutral"}],
            "diary_suggestions": [], "goal_suggestions": [],
        }, ensure_ascii=False)
        return _FakeResp(200, {"choices": [{"message": {"content": content}}]}, b"audio-bytes")


# ---------------------------------------------------------------------------
# Fix 1 — content-bearing prompts, independent keywords, speaker validation
# ---------------------------------------------------------------------------


def test_live_prompt_carries_user_text_facts_source_and_candidate(monkeypatch):
    monkeypatch.setattr("app.providers.httpx.Client", _CaptureClient)
    fact = Fact(id="f1", label="睡眠时长", value="7 小时", source=SourceType.wearable, day="2026-12-10")
    candidate = TopicCandidate(
        id="c1", title="多模态开源项目", source="public", source_name="GitHub",
        url="https://github.com/example", index=0,
    )
    generate_turn(make_turn(
        ChatMode.physical, text="昨晚睡得一般，想看多模态研究",
        facts=[fact], candidates=[candidate],
        provider_configs={"physical": DEEPSEEK},
        interest_keywords=["多模态"],
    ))
    prompt = _CaptureClient.last_body["messages"][1]["content"]
    assert "昨晚睡得一般" in prompt          # real user message, not (supplied)
    assert "7 小时" in prompt
    assert "来源 wearable" in prompt          # source identifier preserved
    assert "多模态开源项目" in prompt
    assert "https://github.com/example" in prompt
    assert "【实时候选】" in prompt
    assert "本角色专属关键词：运动、睡眠" in prompt
    assert "用户允许共享的兴趣关键词：多模态" in prompt


def test_live_prompt_has_two_independent_keyword_sets():
    """A physical turn never carries 小栖's keywords and vice versa."""
    from tests.conftest import personas
    request = make_turn(ChatMode.physical, provider_configs={"physical": DEEPSEEK})
    phys = _live_user_prompt(request, Role.physical, personas()[0], None, [], ["运动", "睡眠"], Usecase.body)
    psych = _live_user_prompt(
        make_turn(ChatMode.psychological), Role.psychological, personas()[1], None, [], ["阅读", "研究"], Usecase.mind
    )
    assert "阅读、研究" not in phys
    assert "运动、睡眠" not in psych
    assert "运动、睡眠" in phys
    assert "阅读、研究" in psych


@pytest.mark.parametrize("mode,expected", [
    (ChatMode.physical, "physical"),
    (ChatMode.psychological, "psychological"),
])
def test_mock_private_rejects_wrong_speaker(monkeypatch, mode, expected):
    """Both mock and live modes validate the speaker; a private chat only accepts its role."""
    monkeypatch.setattr(
        "app.generation._build_physical_payload" if expected == "physical" else
        "app.generation._build_psychological_payload",
        lambda *a, **k: {"messages": [
            {"speaker": "physical", "text": "阿衡说"},
            {"speaker": "psychological", "text": "小栖说"},
        ], "diary_suggestions": [], "goal_suggestions": []},
    )
    result = generate_turn(make_turn(mode))
    assert [m.speaker for m in result.messages] == [expected]
    assert result.mode_used == "mock"


def test_live_private_ignores_wrong_speaker(monkeypatch):
    _CaptureClient.speaker = "psychological"
    _CaptureClient.content = json.dumps({
        "messages": [{"speaker": "psychological", "text": "串台", "mood": "neutral"}],
        "diary_suggestions": [], "goal_suggestions": [],
    }, ensure_ascii=False)
    monkeypatch.setattr("app.providers.httpx.Client", _CaptureClient)
    result = generate_turn(make_turn(ChatMode.physical, provider_configs={"physical": DEEPSEEK}))
    # physical private must not accept the psychological message; it falls back.
    assert all(m.speaker == "physical" for m in result.messages)
    assert result.mode_used == "mock"
    _CaptureClient.content = None
    _CaptureClient.speaker = "physical"


# ---------------------------------------------------------------------------
# Fix 2 — group/watch relevance, classification, diary isolation
# ---------------------------------------------------------------------------


def test_group_reply_changes_with_user_sentence():
    a = generate_turn(make_turn(ChatMode.group, text="我昨晚只睡了五小时，很担心"))
    b = generate_turn(make_turn(ChatMode.group, text="我在看一个开源项目，想聊研究兴趣"))
    assert a.messages[0].text != b.messages[0].text
    assert "五小时" in a.messages[0].text
    assert "开源项目" in b.messages[1].text
    assert a.usecase != b.usecase
    # physical first, two distinguishable roles
    assert [m.speaker for m in a.messages] == ["physical", "psychological"]


@pytest.mark.parametrize("text,expected", [
    ("今天心率偏高", Usecase.body),
    ("我有点焦虑", Usecase.mind),
    ("看一个开源项目", Usecase.public_topic),
    ("讲一个虚构故事", Usecase.fiction),
])
def test_usecase_classification(text, expected):
    assert _classify_usecase(make_turn(ChatMode.group, text=text)) == expected


def test_watch_caps_rounds_and_ignores_user_text():
    r = generate_turn(make_turn(
        ChatMode.watch, topic=Topic.wellbeing, text="不该出现的原文", summary="授权摘要"
    ))
    assert len(r.messages) <= 6
    assert all("不该出现的原文" not in m.text for m in r.messages)
    assert r.messages[0].speaker == "physical"


def test_private_diary_isolation():
    """Personal summary carries user data; AI fiction diary carries none."""
    r = generate_turn(make_turn(
        ChatMode.physical, text="我昨天失眠很难受",
        facts=[Fact(id="f1", label="睡眠", value="3 小时", source=SourceType.self_report, day="2026-12-10")],
    ))
    kinds = {d.kind.value for d in r.diary_suggestions}
    assert {"physical", "ai"} <= kinds
    personal = next(d for d in r.diary_suggestions if d.kind.value == "physical")
    fiction = next(d for d in r.diary_suggestions if d.kind.value == "ai")
    assert "失眠" in personal.body and "3 小时" in personal.body
    assert "失眠" not in fiction.body
    assert "3 小时" not in fiction.body
    assert "虚构" in fiction.body


# ---------------------------------------------------------------------------
# Fix 4 — memory decay, allowed scope, single/dual comparison
# ---------------------------------------------------------------------------


def _memory_item(mid="m1", scope=MemoryScope.shared, days=0, weight=None, pinned=False):
    from datetime import date, timedelta
    day = (date(2026, 12, 10) - timedelta(days=days)).isoformat()
    return MemoryItem(id=mid, text=f"偏好{mid}", scope=scope, source=SourceType.chat_summary,
                      confirmed_on=day, recency_weight=weight, pinned=pinned)


def test_memory_only_from_allowed_scope_and_decayed():
    ctx = make_turn(ChatMode.physical).context
    ctx.memory_items = [
        _memory_item("shared", MemoryScope.shared, 0),
        _memory_item("old", MemoryScope.shared, 60),
        _memory_item("secret", MemoryScope.psychological, 0),  # other role's private
        _memory_item("pinned", MemoryScope.shared, 100, pinned=True),
    ]
    ctx.memory_access = [MemoryScope.shared]
    ctx.memory_half_life_days = 30
    got = _retrieve_memory(ctx, Role.physical, "2026-12-10")
    ids = [m.id for m in got]
    assert "secret" not in ids
    assert ids[0] == "shared"  # newest first
    assert "pinned" in ids     # pinned survives older age


def test_business_recency_weight_is_used():
    ctx = make_turn(ChatMode.physical).context
    ctx.memory_items = [
        _memory_item("low", MemoryScope.shared, 0, weight=0.1),
        _memory_item("high", MemoryScope.shared, 100, weight=0.9),
    ]
    ctx.memory_access = [MemoryScope.shared]
    assert _retrieve_memory(ctx, Role.physical, "2026-12-10")[0].id == "high"


def test_with_vs_without_memory_and_single_vs_dual():
    mem = _memory_item("m1", MemoryScope.shared, 0)
    base = dict(text="帮我看看作息", facts=[Fact(id="f", label="睡眠", value="7 小时",
                                                  source=SourceType.wearable, day="2026-12-10")])
    no_mem = generate_turn(make_turn(ChatMode.physical, **base))
    with_mem = generate_turn(make_turn(ChatMode.physical, **base, memory_items=[mem],
                                       memory_access=[MemoryScope.shared]))
    assert "偏好m1" in with_mem.messages[0].text
    assert "偏好m1" not in no_mem.messages[0].text

    single = generate_turn(make_turn(ChatMode.physical, **base, personas_=single_persona()))
    dual = generate_turn(make_turn(ChatMode.physical, **base))
    assert [m.speaker for m in single.messages] == ["physical"]
    assert [m.speaker for m in dual.messages] == ["physical"]
    assert single.messages[0].text == dual.messages[0].text  # same input, same legal scope


# ---------------------------------------------------------------------------
# Fix 4 — long-form book breakpoint
# ---------------------------------------------------------------------------


def test_long_book_reaches_60k_with_breakpoints(tmp_path, monkeypatch):
    monkeypatch.setattr(generation, "BOOK_DIR", tmp_path)
    req = BookStartRequest(role=Role.physical, name="阿衡", age=22, max_age=30,
                           keywords=["运动"], target_chars=60000)
    state = generation.start_book(req)
    assert state.book_id and len(state.chapters) == 30
    assert state.character_card.worldview
    assert state.important_people

    # Generate in two batches to exercise the retry breakpoint.
    part = generation.generate_book_chapters(BookGenerateRequest(book_id=state.book_id, max_chapters=10))
    assert part.next_age == 11 and part.status == "generating"
    assert part.total_chars > 0

    final = generation.generate_book_chapters(BookGenerateRequest(book_id=state.book_id, max_chapters=30))
    assert final.status == "ready"
    assert all(c.status == "done" for c in final.chapters)
    assert all(c.summary for c in final.chapters)
    assert all(c.key_facts for c in final.chapters)
    assert final.total_chars >= 60000  # ~六万字 per role
    # Reload = persisted state
    assert generation.load_book(state.book_id).total_chars == final.total_chars


# ---------------------------------------------------------------------------
# Fix 5 — topics, interest vs role keywords, not interested, demo/real
# ---------------------------------------------------------------------------


def test_topic_ranking_interests_vs_role_and_not_interested():
    # Index must match the list position; real topics need url + source_name.
    interest = TopicCandidate(id="i", title="多模态开源项目", source="public", source_name="GitHub",
                              url="https://github.com/i", index=0)
    role = TopicCandidate(id="r", title="睡眠研究", source="public", source_name="PubMed",
                          url="https://pubmed.example/r", index=1)
    demo = TopicCandidate(id="d", title="示例新闻", source="public", demo=True, index=2)
    ranked = rank_topics([interest, role, demo], ["多模态"], ["睡眠"], [])
    assert [c.id for c, _ in ranked][0] == "i"  # interest outranks role keyword
    blocked = rank_topics([interest, role], ["多模态"], ["睡眠"], ["多模态"])
    assert [c.id for c, _ in blocked] == ["r"]


def test_topic_index_and_source_validation():
    good = TopicCandidate(id="g", title="项目", source="public", source_name="GitHub",
                          url="https://github.com/x", index=0)
    bad_index = TopicCandidate(id="b", title="项目2", source="public", source_name="X",
                               url="https://x.example", index=9)
    no_source = TopicCandidate(id="s", title="无来源", source="", index=1)
    ranked = rank_topics([good, bad_index, no_source], [], [], [])
    assert [c.id for c, _ in ranked] == ["g"]


def test_demo_topic_labelled_in_response():
    demo = TopicCandidate(id="d", title="示例新闻", source="public", demo=True, index=0)
    r = generate_turn(make_turn(ChatMode.psychological, text="看看示例", candidates=[demo]))
    assert "【示例】" in r.messages[0].text
    assert r.messages[0].topic_demo is True


# ---------------------------------------------------------------------------
# Fix 3 — vision / voice / degradation
# ---------------------------------------------------------------------------


def test_vision_mock_asks_for_portion_without_calories():
    r = analyze_image(VisionAnalyzeRequest(image_base64=base64.b64encode(b"x").decode(),
                                           text="一碗米饭"))
    assert r.portion_known is False
    assert r.estimate_range_kcal is None
    assert "份量" in r.note or "补充" in r.note
    assert r.mode_used == "mock"


def test_vision_live_parses_ingredients_and_uncertainty(monkeypatch):
    class _VisionClient(_CaptureClient):
        def post(self, url, **kwargs):
            _CaptureClient.last_body = kwargs.get("json", {})
            content = json.dumps({
                "ingredients": ["米饭", "鸡胸肉"], "portion": "200 克",
                "portion_known": True, "estimate_range_kcal": "350-450 千卡",
                "note": "估算范围，以称量为准",
            }, ensure_ascii=False)
            return _FakeResp(200, {"choices": [{"message": {"content": content}}]})
    monkeypatch.setattr("app.providers.httpx.Client", _VisionClient)
    r = analyze_image(VisionAnalyzeRequest(
        image_base64=base64.b64encode(b"x").decode(),
        provider_config={"provider_id": "doubao", "model": "doubao-seed-2-1-pro-260915",
                         "api_key": "sk-test-b", "vision_model": "doubao-vision"},
    ))
    assert r.ingredients == ["米饭", "鸡胸肉"]
    assert r.portion_known is True
    assert "350-450" in r.estimate_range_kcal
    assert r.mode_used == "live"
    msg = _CaptureClient.last_body["messages"][1]["content"]
    assert isinstance(msg, list) and any(p.get("type") == "image_url" for p in msg)


def test_voice_mock_is_draft_and_live_roundtrip(monkeypatch):
    t = transcribe_audio(TranscribeRequest(audio_base64=base64.b64encode(b"x").decode()))
    assert t.draft is True and t.mode_used == "mock"
    s = synthesize_speech(SynthesizeRequest(text="你好"))
    assert s.audio_base64 is None and s.mode_used == "mock"

    class _VoiceClient(_CaptureClient):
        def post(self, url, **kwargs):
            _CaptureClient.last_url = url
            _CaptureClient.last_kwargs = kwargs
            if "transcriptions" in url:
                return _FakeResp(200, {"text": "我有点焦虑"})
            return _FakeResp(200, {}, b"mp3-bytes")
    monkeypatch.setattr("app.providers.httpx.Client", _VoiceClient)
    cfg = ProviderConfig(provider_id="doubao", model="m", api_key="sk-test-b")
    live_t = transcribe_audio(TranscribeRequest(audio_base64=base64.b64encode(b"x").decode(),
                                                provider_config=cfg))
    assert live_t.text == "我有点焦虑" and live_t.draft is True
    live_s = synthesize_speech(SynthesizeRequest(text="你好", provider_config=cfg))
    assert live_s.mode_used == "live" and live_s.audio_base64
    assert "sk-test-b" not in json.dumps(live_s.model_dump())


def test_model_test_missing_key_is_400_not_degraded(client: TestClient):
    r = client.post("/internal/v1/model/test", json={
        "role": "physical",
        "provider_config": {"provider_id": "deepseek", "model": "deepseek-v4-flash"},
    })
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "missing_api_key"
    assert "sk-test" not in r.text


def test_timeout_degradation_to_mock(monkeypatch):
    class _Timeout:
        def __init__(self, **_): pass
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def post(self, *a, **k): raise httpx.TimeoutException("timeout")
    monkeypatch.setattr("app.providers.httpx.Client", _Timeout)
    monkeypatch.setattr(generation, "DEGRADE_ON_ERROR", True)
    r = generate_turn(make_turn(ChatMode.physical, provider_configs={"physical": DEEPSEEK}))
    assert r.mode_used == "mock"
    assert r.degraded_reason == "upstream_timeout"
    assert r.messages and r.messages[0].speaker == "physical"
    monkeypatch.setattr(generation, "DEGRADE_ON_ERROR", False)
