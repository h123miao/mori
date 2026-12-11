"""Model providers: deterministic keyless MockProvider + OpenAI-compatible HTTP adapter.

Security rules:
- API keys are held in memory only, never logged or echoed in any response.
- Network calls happen ONLY for an explicitly configured provider_id in the
  server-side whitelist. Default configuration is mock and offline.
- Upstream failures have stable, reproducible error codes for the business layer.
- Voice/vision endpoints are resolved server-side too: the client may only send
  model IDs or provider_id, never a URL.

Round-1 fix: full Doubao low-cost adaptation (chat / vision / ASR / TTS),
no-personal-data probe, and explicit mock degradation on upstream failure.
"""

from __future__ import annotations

import base64
import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any

import httpx

from .models import ProviderConfig, ProviderId

logger = logging.getLogger("mori.companion.providers")

# Server-side address whitelist. The client can never choose an arbitrary URL:
# it may only select provider_id, and the address is resolved here.
LIVE_PROVIDERS = {"server_configured", "deepseek", "doubao"}

# DeepSeek (生理搭子): OpenAI-compatible base_url.
#   https://api-docs.deepseek.com  -> base_url https://api.deepseek.com
# Doubao / 火山方舟 (心理搭子): OpenAI-compatible base_url.
#   https://volcengine.com/docs/82379/1330626
#   -> https://ark.cn-beijing.volces.com/api/v3
# server_configured: generic compatible endpoint (kept for Qianwen/DashScope).
#   https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope
PROVIDER_WHITELIST: dict[str, str] = {
    "server_configured": os.getenv(
        "MORI_COMPANION_LLM_BASE_URL",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
    ).rstrip("/"),
    "deepseek": os.getenv(
        "MORI_COMPANION_DEEPSEEK_BASE_URL",
        "https://api.deepseek.com",
    ).rstrip("/"),
    "doubao": os.getenv(
        "MORI_COMPANION_DOUBAO_BASE_URL",
        "https://ark.cn-beijing.volces.com/api/v3",
    ).rstrip("/"),
}

# Voice endpoints are also resolved server-side. They are overridable so the
# business side can pin the exact 火山方舟 product/region actually opened.
VOICE_WHITELIST: dict[str, str] = {
    "asr": os.getenv(
        "MORI_COMPANION_DOUBAO_ASR_URL",
        "https://ark.cn-beijing.volces.com/api/v3/audio/transcriptions",
    ).rstrip("/"),
    "tts": os.getenv(
        "MORI_COMPANION_DOUBAO_TTS_URL",
        "https://ark.cn-beijing.volces.com/api/v3/audio/speech",
    ).rstrip("/"),
}

# Recommended model IDs. These are defaults only — the business layer may override
# `model` (e.g. Doubao Model ID / endpoint ID opened in 火山方舟 console).
DEFAULT_MODELS: dict[str, str] = {
    "deepseek": os.getenv("MORI_COMPANION_DEEPSEEK_MODEL", "deepseek-flash"),
    "doubao": os.getenv("MORI_COMPANION_DOUBAO_MODEL", "doubao-seed-2-1-lite-260915"),
    "server_configured": os.getenv("MORI_COMPANION_LLM_MODEL", "qwen-plus"),
}
DEFAULT_CAPABILITY_MODELS: dict[str, dict[str, str]] = {
    "deepseek": {"vision_model": os.getenv("MORI_COMPANION_DEEPSEEK_VISION_MODEL", "deepseek-flash")},
    "doubao": {
        "vision_model": os.getenv("MORI_COMPANION_DOUBAO_VISION_MODEL", "doubao-seed-2-1-lite-260915"),
        "asr_model": os.getenv("MORI_COMPANION_DOUBAO_ASR_MODEL", "doubao-asr"),
        "tts_model": os.getenv("MORI_COMPANION_DOUBAO_TTS_MODEL", "doubao-tts"),
    },
}

# Some providers accept a `thinking` switch to keep structured output fast/stable.
_THINKING = os.getenv("MORI_COMPANION_LIVE_THINKING", "disabled")
THINKING_BODY: dict[str, dict[str, str]] | None = (
    {"thinking": {"type": _THINKING}} if _THINKING in {"enabled", "disabled"} else None
)

PROBE_USER_PROMPT = "Reply with a minimal JSON object: {\"status\":\"ok\"}. No personal data."


class ProviderError(Exception):
    """Stable error surface; code is safe to expose, message never contains secrets."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class GenerationTask:
    """Provider-agnostic task. System rules are fixed; payload is content data only."""

    task_type: str  # "turn" | "book" | "summary" | "probe" | "vision"
    system_prompt: str
    user_prompt: str
    mock_payload: dict[str, Any] = field(default_factory=dict)


class BaseProvider:
    name: str = "base"
    is_mock: bool = True

    def generate(self, task: GenerationTask, config: ProviderConfig | None) -> dict[str, Any]:
        raise NotImplementedError

    def vision(self, task: GenerationTask, config: ProviderConfig | None,
               image_base64: str, image_mime: str) -> dict[str, Any]:
        raise ProviderError("capability_unavailable", "vision is not available on this provider")

    def transcribe(self, config: ProviderConfig | None,
                   audio_base64: str, audio_mime: str) -> dict[str, Any]:
        raise ProviderError("capability_unavailable", "ASR is not available on this provider")

    def synthesize(self, config: ProviderConfig | None,
                   text: str, voice: str | None) -> dict[str, Any]:
        raise ProviderError("capability_unavailable", "TTS is not available on this provider")


class MockProvider(BaseProvider):
    """Keyless, deterministic, offline. Mock data is preset and never claims realtime."""

    name = "mock"
    is_mock = True

    def generate(self, task: GenerationTask, config: ProviderConfig | None) -> dict[str, Any]:
        logger.info("provider=mock task=%s", task.task_type)
        return json.loads(json.dumps(task.mock_payload, ensure_ascii=False))

    def vision(self, task: GenerationTask, config: ProviderConfig | None,
               image_base64: str, image_mime: str) -> dict[str, Any]:
        logger.info("provider=mock task=vision outcome=capability_not_verified")
        # Mock never guesses calories: portion is unknown until the user supplies it.
        return {
            "ingredients": [],
            "portion": None,
            "portion_known": False,
            "estimate_range_kcal": None,
            "note": "模拟模式未验证图像识别；请补充食材、重量和烹调信息，暂不给热量数字。",
        }

    def transcribe(self, config: ProviderConfig | None,
                   audio_base64: str, audio_mime: str) -> dict[str, Any]:
        logger.info("provider=mock task=asr")
        return {
            "text": "",
            "mode_used": "mock",
            "draft": True,
            "note": "模拟模式不会识别音频；这是可更正的草稿，用户确认前不得进入会话。",
        }

    def synthesize(self, config: ProviderConfig | None,
                   text: str, voice: str | None) -> dict[str, Any]:
        logger.info("provider=mock task=tts")
        return {
            "audio_base64": None,
            "audio_mime": "audio/mpeg",
            "mode_used": "mock",
            "note": "模拟模式不合成音频；配置 doubao 并提供密钥后可实测。",
        }


class OpenAICompatibleProvider(BaseProvider):
    """HTTP adapter for OpenAI-compatible endpoints (DeepSeek / Doubao / Qianwen).

    Also handles Doubao vision, ASR and TTS through server-side whitelisted URLs.
    """

    name = "openai_compatible"
    is_mock = False

    def __init__(self, timeout: float | None = None) -> None:
        self._timeout = timeout or float(os.getenv("MORI_COMPANION_LLM_TIMEOUT", "24"))

    # -- shared HTTP helpers -------------------------------------------------
    @staticmethod
    def _require_live(config: ProviderConfig | None) -> str:
        if config is None:
            raise ProviderError("missing_api_key", "api_key is required for live calls")
        pid = config.provider_id.value
        if pid not in LIVE_PROVIDERS:
            raise ProviderError("invalid_provider", "provider_id is not allowed for live calls")
        if not config.api_key:
            raise ProviderError("missing_api_key", "api_key is required for live calls")
        return pid

    def _headers(self, config: ProviderConfig) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {config.api_key}",
            "Content-Type": "application/json",
        }

    def _post(self, url: str, *, headers: dict[str, str],
              body: dict[str, Any] | None = None, **kwargs: Any) -> httpx.Response:
        try:
            with httpx.Client(timeout=self._timeout) as client:
                return client.post(url, headers=headers, json=body, **kwargs)
        except httpx.TimeoutException:
            logger.warning("provider=live task=http outcome=timeout")
            raise ProviderError("upstream_timeout", "model provider timed out")
        except httpx.RequestError:
            logger.warning("provider=live task=http outcome=connection_error")
            raise ProviderError("upstream_connection_error", "model provider connection failed")

    @staticmethod
    def _check_status(response: httpx.Response, task: str) -> None:
        if response.status_code >= 500:
            logger.warning("provider=live task=%s outcome=http_5xx", task)
            raise ProviderError("upstream_http_error", f"model provider returned HTTP {response.status_code}")
        if response.status_code >= 400:
            # 401/429 etc. — message is generic, never includes the key.
            logger.warning("provider=live task=%s outcome=http_4xx status=%s", task, response.status_code)
            raise ProviderError("upstream_rejected", f"model provider rejected request (HTTP {response.status_code})")

    @staticmethod
    def _json_content(response: httpx.Response, task: str) -> dict[str, Any]:
        try:
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
            parsed = json.loads(content)
        except (ValueError, KeyError, IndexError, TypeError):
            logger.warning("provider=live task=%s outcome=invalid_json", task)
            raise ProviderError("invalid_json", "model provider returned unparsable JSON")
        if not isinstance(parsed, dict):
            raise ProviderError("invalid_json", "model provider JSON must be an object")
        return parsed

    # -- chat ---------------------------------------------------------------
    def generate(self, task: GenerationTask, config: ProviderConfig | None) -> dict[str, Any]:
        pid = self._require_live(config)
        assert config is not None
        base_url = PROVIDER_WHITELIST.get(pid)
        if not base_url:
            raise ProviderError("invalid_provider", "no whitelisted address for provider_id")

        url = f"{base_url}/chat/completions"
        body: dict[str, Any] = {
            "model": DEFAULT_MODELS[pid] if config.model == "default" else config.model,
            "messages": [
                {"role": "system", "content": task.system_prompt},
                {"role": "user", "content": task.user_prompt},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.2,
            "max_tokens": 64 if task.task_type == "probe" else 2048,
        }
        # DeepSeek v4 and Doubao accept a `thinking` switch; keep non-thinking by
        # default for fast, stable structured output. Generic provider leaves it out.
        if pid in {"deepseek", "doubao"} and THINKING_BODY:
            body.update(THINKING_BODY)
        response = self._post(url, headers=self._headers(config), body=body)
        self._check_status(response, task.task_type)
        return self._json_content(response, task.task_type)

    # -- vision -------------------------------------------------------------
    def vision(self, task: GenerationTask, config: ProviderConfig | None,
               image_base64: str, image_mime: str) -> dict[str, Any]:
        pid = self._require_live(config)
        assert config is not None
        if pid not in DEFAULT_CAPABILITY_MODELS:
            raise ProviderError("capability_unavailable", "no vision endpoint for this provider")
        base_url = PROVIDER_WHITELIST[pid]
        model = config.vision_model or DEFAULT_CAPABILITY_MODELS[pid]["vision_model"]
        if not config.vision_model and pid == "doubao" and config.model != "default":
            model = config.model
        url = f"{base_url}/chat/completions"
        data_uri = f"data:{image_mime or 'image/jpeg'};base64,{image_base64}"
        body: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": task.system_prompt},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": task.user_prompt},
                        {"type": "image_url", "image_url": {"url": data_uri}},
                    ],
                },
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.1,
            "max_tokens": 1024,
        }
        if THINKING_BODY:
            body.update(THINKING_BODY)
        response = self._post(url, headers=self._headers(config), body=body)
        self._check_status(response, "vision")
        raw = self._json_content(response, "vision")
        ingredients = raw.get("ingredients")
        portion = raw.get("portion")
        known = raw.get("portion_known") is True and isinstance(portion, str) and bool(portion.strip())
        return {
            "ingredients": [x for x in ingredients if isinstance(x, str)][:20] if isinstance(ingredients, list) else [],
            "portion": portion if known else None,
            "portion_known": known,
            "estimate_range_kcal": (
                raw["estimate_range_kcal"] if known and isinstance(raw.get("estimate_range_kcal"), str) else None
            ),
            "note": (str(raw.get("note") or "仅为估算范围，请以包装或称重为准。")
                     if known else "份量或烹调信息不足，请补充重量及做法。"),
        }

    # -- ASR / TTS ----------------------------------------------------------
    def transcribe(self, config: ProviderConfig | None,
                   audio_base64: str, audio_mime: str) -> dict[str, Any]:
        pid = self._require_live(config)
        assert config is not None
        if pid != "doubao":
            raise ProviderError("capability_unavailable", "ASR is only enabled for doubao")
        model = config.asr_model or DEFAULT_CAPABILITY_MODELS["doubao"]["asr_model"]
        url = VOICE_WHITELIST["asr"]
        try:
            audio_bytes = base64.b64decode(audio_base64, validate=True)
        except (ValueError, TypeError):
            raise ProviderError("invalid_audio", "audio_base64 is not valid base64")
        # OpenAI-compatible transcription uses multipart/form-data.
        headers = {"Authorization": f"Bearer {config.api_key}"}
        try:
            with httpx.Client(timeout=self._timeout) as client:
                response = client.post(
                    url,
                    headers=headers,
                    data={"model": model},
                    files={"file": ("clip.webm", audio_bytes, audio_mime or "audio/webm")},
                )
        except httpx.TimeoutException:
            logger.warning("provider=live task=asr outcome=timeout")
            raise ProviderError("upstream_timeout", "model provider timed out")
        except httpx.RequestError:
            logger.warning("provider=live task=asr outcome=connection_error")
            raise ProviderError("upstream_connection_error", "model provider connection failed")
        self._check_status(response, "asr")
        try:
            text = str(response.json().get("text") or "")
        except (ValueError, AttributeError):
            logger.warning("provider=live task=asr outcome=invalid_json")
            raise ProviderError("invalid_json", "model provider returned unparsable JSON")
        return {"text": text[:4000], "mode_used": "live", "draft": True,
                "note": "转写为草稿，用户可更正后再确认发送（与文字使用同一会话）。"}

    def synthesize(self, config: ProviderConfig | None,
                   text: str, voice: str | None) -> dict[str, Any]:
        pid = self._require_live(config)
        assert config is not None
        if pid != "doubao":
            raise ProviderError("capability_unavailable", "TTS is only enabled for doubao")
        model = config.tts_model or DEFAULT_CAPABILITY_MODELS["doubao"]["tts_model"]
        url = VOICE_WHITELIST["tts"]
        body: dict[str, Any] = {
            "model": model,
            "input": text[:4000],
            "voice": voice or "default",
            "response_format": "mp3",
        }
        response = self._post(url, headers=self._headers(config), body=body)
        self._check_status(response, "tts")
        audio = getattr(response, "content", b"") or b""
        if not audio:
            logger.warning("provider=live task=tts outcome=empty_audio")
            raise ProviderError("invalid_audio", "model provider returned empty audio")
        return {
            "audio_base64": base64.b64encode(audio).decode("ascii"),
            "audio_mime": "audio/mpeg",
            "mode_used": "live",
            "note": "合成成功；播放与用户确认由业务层负责。",
        }


def select_provider(config: ProviderConfig | None) -> BaseProvider:
    """Select provider by server-side whitelist; unknown/missing config falls back to mock."""
    if config is None or config.provider_id == ProviderId.mock:
        return MockProvider()
    if config.provider_id.value in LIVE_PROVIDERS:
        return OpenAICompatibleProvider()
    # Defensive default — Pydantic enum already blocks other values.
    return MockProvider()


def probe_message(role: str, model_status: str) -> str:
    """No-personal-data probe description for /internal/v1/model/test."""
    return f"role={role} status={model_status} probe=minimal_no_personal_data"
