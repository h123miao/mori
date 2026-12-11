import json

import httpx

from app import generation, providers
from app.models import ProviderConfig, TranscribeRequest, VisionAnalyzeRequest


def test_deepseek_flash_vision_uses_configured_endpoint_and_rejects_unqualified_estimate(monkeypatch):
    calls = []

    def post(_, url, **kwargs):
        calls.append((url, kwargs["body"]))
        output = {"ingredients": ["米饭"], "portion": "半碗", "portion_known": "false",
                  "estimate_range_kcal": "100–200 千卡"}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(output)}}]})

    monkeypatch.setattr(providers.OpenAICompatibleProvider, "_post", post)
    result = generation.analyze_image(VisionAnalyzeRequest(
        image_base64="eA==", provider_config=ProviderConfig(
            provider_id="deepseek", model="deepseek-flash", api_key="test-key"
        ),
    ))
    url, body = calls[0]
    assert url == "https://api.deepseek.com/chat/completions"
    assert body["model"] == "deepseek-flash"
    assert body["messages"][1]["content"][1]["image_url"]["url"] == "data:image/jpeg;base64,eA=="
    assert result.portion_known is False
    assert result.estimate_range_kcal is None


def test_local_transcription_runs_without_cloud_permissions(monkeypatch):
    monkeypatch.setenv("MORI_VOSK_MODEL_PATH", "local-model")
    from app import local_voice
    monkeypatch.setattr(local_voice, "recognize", lambda *args: "今天高数考试结束了")
    result = generation.transcribe_audio(TranscribeRequest(audio_base64="eA==", audio_mime="audio/mp4"))
    assert result.mode_used == "local" and result.draft
    assert result.text == "今天高数考试结束了"
