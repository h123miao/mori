"""Round-6 acceptance tests (offline: mock + substitute providers only).

No real credential and no personal data are used. Every stub is labelled by
its test name; real calls are reported separately in HANDOFF.md.
"""

from __future__ import annotations

import base64
import json
from datetime import date, timedelta
from types import SimpleNamespace

import httpx
import pytest

from app import generation, local_voice, providers
from app.generation import _live_user_prompt, _retrieve_memory, generate_turn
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
    SynthesizeRequest,
    Topic,
    TopicCandidate,
    TranscribeRequest,
    TurnRequest,
    Usecase,
    VisionAnalyzeRequest,
)
from app.providers import ProviderError
from tests.conftest import make_turn, personas

DEEPSEEK_SHARED = {"provider_id": "deepseek", "model": "deepseek-flash", "api_key": "sk-test-shared"}


class _Resp:
    def __init__(self, data=None, content: bytes = b"", status_code: int = 200):
        self._data = data or {}
        self.content = content
        self.status_code = status_code

    def json(self):
        return self._data


class _DeepSeekCapture:
    """Substitute DeepSeek endpoint: records both role prompts."""

    calls: list["_DeepSeekCapture"] = []

    def __init__(self, **_kwargs):
        self.url = ""
        self.body: dict = {}
        self.__class__.calls.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def post(self, url, **kwargs):
        self.url = url
        self.body = kwargs.get("json", {}) or {}
        prompt = self.body.get("messages", [{}])[1].get("content", "")
        role = "psychological" if "本轮只生成 speaker=psychological" in prompt else "physical"
        content = {
            "messages": [{"speaker": role, "text": f"{role} 的可共享发言", "mood": "neutral"}],
            "diary_suggestions": [], "goal_suggestions": [],
        }
        return _Resp({"choices": [{"message": {"content": json.dumps(content, ensure_ascii=False)}}]})


# ---------------------------------------------------------------------------
# 1. Dual roles / four sessions / peer continuation / media detection
# ---------------------------------------------------------------------------


def test_shared_deepseek_credential_assembles_two_independent_prompts(monkeypatch):
    _DeepSeekCapture.calls = []
    monkeypatch.setattr("app.providers.httpx.Client", _DeepSeekCapture)
    resp = generate_turn(make_turn(
        ChatMode.group,
        provider_configs={"shared": DEEPSEEK_SHARED},
        interest_keywords=["多模态"],
    ))
    assert len(_DeepSeekCapture.calls) == 2
    assert all(c.url.startswith("https://api.deepseek.com/") for c in _DeepSeekCapture.calls)
    p_prompt = _DeepSeekCapture.calls[0].body["messages"][1]["content"]
    s_prompt = _DeepSeekCapture.calls[1].body["messages"][1]["content"]
    assert "本角色专属关键词：运动、睡眠" in p_prompt
    assert "本角色专属关键词：阅读、研究" in s_prompt
    assert "阅读、研究" not in p_prompt.split("本角色专属关键词：")[1].split("\n")[0]
    # The second role sees the first role's shareable statement from this round.
    assert "同轮第一位搭子的可共享发言：physical 的可共享发言" in s_prompt
    assert "reply_to" in s_prompt
    assert [m.speaker for m in resp.messages] == ["physical", "psychological"]
    assert resp.messages[1].reply_to == "physical"
    assert resp.mode_used == "live"


@pytest.mark.parametrize("mode,kw", [
    (ChatMode.group, {"text": "今天心率有点高"}),
    (ChatMode.watch, {"topic": Topic.news, "text": "不应进入对被忽略"}),
])
def test_mock_peer_continuation_and_topic_validation(mode, kw):
    # A watch turn selects a candidate only by an explicit reviewed source/id.
    source = "news" if mode == ChatMode.watch else "public"
    demo = TopicCandidate(id="d1", title="示例开源项目", source=source, demo=True, index=0)
    resp = generate_turn(make_turn(mode, candidates=[demo], **kw))
    assert len(resp.messages) >= 2
    second = next(m for m in resp.messages if m.speaker == "psychological")
    assert second.reply_to == "physical"
    assert "接着" in second.text
    assert all(m.topic_id in {"d1", None} for m in resp.messages)
    assert any(m.topic_demo is True for m in resp.messages)
    # A stable animation tag per independent bubble plus a room tag.
    targets = {t.target for t in resp.mood_tags}
    assert {"physical", "psychological", "room"} <= targets
    assert all(t.basis.value == "fictional" for t in resp.mood_tags if t.target != "room")
    if mode == ChatMode.watch:
        assert all("不应进入对被忽略" not in m.text for m in resp.messages)


def test_plain_text_voice_replay_is_not_audio(monkeypatch):
    _DeepSeekCapture.calls = []
    monkeypatch.setattr("app.providers.httpx.Client", _DeepSeekCapture)
    resp = generate_turn(make_turn(
        ChatMode.psychological, text="请语音回放刚才那句，我再说一遍",
        provider_configs={"psychological": DEEPSEEK_SHARED},
    ))
    assert resp.received_media == "text"
    prompt = _DeepSeekCapture.calls[0].body["messages"][1]["content"]
    assert "本轮实际收到的媒介：text" in prompt
    assert all("收到录音" not in m.text for m in resp.messages)

    with_audio = generate_turn(make_turn(
        ChatMode.psychological, audio_base64=base64.b64encode(b"clip").decode(),
        audio_mime="audio/wav",
    ))
    assert with_audio.received_media == "audio"
    assert "录音" in with_audio.messages[0].text  # draft flow is /transcribe, not turn


# ---------------------------------------------------------------------------
# 2. Health facts, tasks, memory, withdrawal and deletion
# ---------------------------------------------------------------------------


def test_wearable_change_only_triggers_question_not_conclusion():
    changed = Fact(id="f1", label="步数", value="4200 步", source=SourceType.wearable,
                   day="2026-12-11", previous_value="8600 步")
    resp = generate_turn(make_turn(ChatMode.physical, facts=[changed]))
    assert "有变化" in resp.messages[0].text and "想问" in resp.messages[0].text
    assert "疾病" not in resp.messages[0].text
    assert all("完成" not in g.title for g in resp.goal_suggestions)


def test_psychological_message_labels_sources():
    fact = Fact(id="f1", label="睡眠时长", value="5 小时", source=SourceType.wearable, day="2026-12-11")
    resp = generate_turn(make_turn(
        ChatMode.psychological, text="昨晚睡得不太好，有点担心", facts=[fact],
    ))
    text = resp.messages[0].text
    assert "【用户表达】" in text and "【设备读数】" in text
    assert "5 小时" in text


def _mem(mid: str, scope=MemoryScope.shared, days: int = 0, deleted: bool = False) -> MemoryItem:
    return MemoryItem(
        id=mid, text=f"偏好{mid}", scope=scope, source=SourceType.chat_summary,
        confirmed_on=(date(2026, 12, 11) - timedelta(days=days)).isoformat(), deleted=deleted,
    )


def test_deleted_memory_and_withdrawn_summary_are_never_reused():
    ctx = make_turn(
        ChatMode.psychological,
        summary="旧摘要：用户曾分享考试压力",
        memory_items=[_mem("live"), _mem("deleted", deleted=True), _mem("secret", MemoryScope.psychological)],
        memory_access=[MemoryScope.shared, MemoryScope.psychological],
    ).context
    assert "deleted" not in [m.id for m in _retrieve_memory(ctx, Role.psychological, "2026-12-11")]
    got = generate_turn(make_turn(
        ChatMode.psychological, text="最近还好",
        summary="旧摘要：用户曾分享考试压力",
        memory_items=[_mem("live"), _mem("deleted", deleted=True)],
        memory_access=[MemoryScope.shared],
    ))
    assert "旧摘要" in got.messages[0].text

    withdrawn = make_turn(
        ChatMode.psychological, text="最近还好", summary="旧摘要：用户曾分享考试压力",
        memory_items=[_mem("live"), _mem("deleted", deleted=True)],
        memory_access=[MemoryScope.shared],
    )
    withdrawn.context.withdrawn_summary = True
    out = generate_turn(withdrawn)
    assert "旧摘要" not in out.messages[0].text
    assert "撤回" in out.messages[0].text
    assert all("偏好deleted" not in d.body for d in out.diary_suggestions)


def test_private_memory_isolation_and_single_vs_dual_control():
    base = dict(text="帮我看看作息")
    other_private = _mem("other", MemoryScope.psychological)
    out = generate_turn(make_turn(
        ChatMode.physical, memory_items=[other_private],
        memory_access=[MemoryScope.shared, MemoryScope.physical], **base,
    ))
    assert "偏好other" not in out.messages[0].text

    single = generate_turn(make_turn(ChatMode.physical, personas_=personas()[:1], **base))
    dual = generate_turn(make_turn(ChatMode.physical, **base))
    assert single.messages[0].text == dual.messages[0].text
    assert [m.speaker for m in single.messages] == ["physical"]


# ---------------------------------------------------------------------------
# 3. Long-form book: failure, retry, continuation and character coherence
# ---------------------------------------------------------------------------


def test_book_failure_retry_continuation_and_coherence(tmp_path, monkeypatch):
    monkeypatch.setattr(generation, "BOOK_DIR", tmp_path)
    # max_age floor is 18; small target keeps the substitute run fast.
    req = BookStartRequest(role=Role.physical, name="阿衡", age=18, max_age=18,
                           keywords=["运动"], target_chars=1000)
    book = generation.start_book(req)

    class _Flaky:
        is_mock = False
        calls = 0
        prompts: list[str] = []

        def generate(self, task, config):
            self.__class__.calls += 1
            self.__class__.prompts.append(task.user_prompt)
            if self.__class__.calls <= 2:
                raise ProviderError("upstream_timeout", "substitute timeout")
            return {"text": "虚" * 600}

    monkeypatch.setattr(generation, "select_provider", lambda config: _Flaky())
    cfg = ProviderConfig(provider_id="deepseek", model="substitute-model")
    failed = generation.generate_book_chapters(BookGenerateRequest(
        book_id=book.book_id, max_chapters=2, provider_config=cfg,
    ))
    assert failed.chapters[0].status == "failed"
    assert failed.chapters[0].error == "upstream_timeout"
    assert failed.chapters[0].retry_count == 2
    assert failed.next_age == 1 and failed.last_error == "upstream_timeout"
    assert generation.load_book(book.book_id).next_age == 1  # persisted breakpoint

    resumed = generation.generate_book_chapters(BookGenerateRequest(
        book_id=book.book_id, max_chapters=20, provider_config=cfg,
    ))
    assert resumed.status == "ready" and resumed.last_error is None
    assert resumed.total_chars >= 1000
    assert all(c.summary and c.key_facts for c in resumed.chapters)
    assert "此前章节虚构事实" in _Flaky.prompts[-1]
    assert "人物卡" in _Flaky.prompts[-1]


# ---------------------------------------------------------------------------
# 4. Meal photo and local Mandarin voice
# ---------------------------------------------------------------------------


def test_vision_known_weight_returns_basis_range_missing_only_asks(monkeypatch):
    seen: list[dict] = []

    def post(_self, url, **kwargs):
        body = kwargs.get("body", {})
        seen.append(body)
        known = "200 克" in str(body)
        out = {
            "ingredients": ["米饭", "鸡胸肉"],
            "portion": "200 克鸡胸肉 + 一碗米饭" if known else None,
            "portion_known": known,
            "estimate_range_kcal": "350–450 千卡" if known else None,
            "note": "按用户称量的 200 克鸡胸肉与一碗米饭估算，误差来自烹调吸油" if known
                    else "份量不足，请补充重量和做法",
        }
        return _Resp({"choices": [{"message": {"content": json.dumps(out, ensure_ascii=False)}}]})

    monkeypatch.setattr(providers.OpenAICompatibleProvider, "_post", post)
    cfg = {"provider_id": "deepseek", "model": "deepseek-flash", "api_key": "sk-test-vision"}
    good = generation.analyze_image(VisionAnalyzeRequest(
        image_base64=base64.b64encode(b"jpeg").decode(), text="鸡胸肉 200 克，米饭一碗",
        provider_config=cfg,
    ))
    assert good.portion_known and "350–450" in good.estimate_range_kcal
    assert "200 克" in good.note
    bad = generation.analyze_image(VisionAnalyzeRequest(
        image_base64=base64.b64encode(b"jpeg").decode(), text="大概吃了些米饭",
        provider_config=cfg,
    ))
    assert not bad.portion_known and bad.estimate_range_kcal is None
    assert "份量" in bad.note
    assert "无需通过照片再次确认" in seen[0]["messages"][1]["content"][0]["text"]


def _patch_vosk(monkeypatch, *, pcm: bytes, text: str):
    monkeypatch.setitem(__import__("sys").modules, "imageio_ffmpeg",
                        SimpleNamespace(get_ffmpeg_exe=lambda: "ffmpeg"))
    monkeypatch.setattr(local_voice.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=pcm))

    class _Rec:
        def __init__(self, _model, _rate):
            pass

        def AcceptWaveform(self, _chunk):
            return True

        def Result(self):
            return json.dumps({"text": text})

        def FinalResult(self):
            return json.dumps({"text": ""})

    monkeypatch.setitem(__import__("sys").modules, "vosk",
                        SimpleNamespace(KaldiRecognizer=_Rec, Model=lambda p: p, SetLogLevel=lambda _n: None))
    local_voice._load_model.cache_clear()


def test_local_voice_clear_noisy_empty_and_unsupported(monkeypatch):
    audio = base64.b64encode(b"wav").decode()

    _patch_vosk(monkeypatch, pcm=b"\x00" * 8000, text="今天高数考试结束了")
    assert local_voice.recognize("model", audio, "audio/wav") == "今天高数考试结束了"

    _patch_vosk(monkeypatch, pcm=b"\x00" * 8000, text="")
    with pytest.raises(ProviderError) as noisy:
        local_voice.recognize("model", audio, "audio/wav")
    assert noisy.value.code == "invalid_audio"

    _patch_vosk(monkeypatch, pcm=b"", text="随便什么")
    with pytest.raises(ProviderError) as empty:
        local_voice.recognize("model", audio, "audio/wav")
    assert empty.value.code == "invalid_audio"

    with pytest.raises(ProviderError) as unsupported:
        local_voice.recognize("model", audio, "audio/x-bad")
    assert unsupported.value.code == "invalid_audio"

    _patch_vosk(monkeypatch, pcm=b"\x00" * 8000, text="方言内容")
    monkeypatch.setenv("MORI_VOSK_MODEL_PATH", "local-model")
    out = generation.transcribe_audio(TranscribeRequest(audio_base64=audio, audio_mime="audio/wav"))
    assert out.mode_used == "local" and out.draft and out.locale == "zh-CN"


def test_mandarin_playback_contract_for_android_tts():
    out = generation.synthesize_speech(SynthesizeRequest(text="今天先整理睡眠记录。"))
    assert out.audio_base64 is None
    assert out.speech_text == "今天先整理睡眠记录。"
    assert out.locale == "zh-CN" and "Android 系统 TTS" in out.note


# ---------------------------------------------------------------------------
# 5. Interest hotspots only from reviewable business candidates
# ---------------------------------------------------------------------------


def test_hotspot_ranking_respects_interest_feedback_and_demo_label():
    interest = TopicCandidate(id="i", title="多模态开源推荐", source="public", source_name="GitHub",
                              url="https://github.com/example", index=0)
    role = TopicCandidate(id="r", title="睡眠研究", source="public", source_name="PubMed",
                          url="https://pubmed.example/r", index=1)
    demo = TopicCandidate(id="d", title="示例新闻", source="public", demo=True, index=2)
    resp = generate_turn(make_turn(
        ChatMode.psychological, text="看看推荐", candidates=[interest, role, demo],
        interest_keywords=["多模态"],
    ))
    assert resp.messages[0].topic_id == "i"
    assert resp.messages[0].topic_demo is False
    assert "多模态开源推荐" in resp.messages[0].text

    blocked = make_turn(
        ChatMode.psychological, text="看看推荐", candidates=[interest, role],
        interest_keywords=["多模态"],
    )
    blocked.context.not_interested = ["多模态"]
    out = generate_turn(blocked)
    assert out.messages[0].topic_id == "r"
    assert all(m.topic_id != "i" for m in out.messages)
