"""Optional on-host Mandarin speech recognition (local, no cloud credential).

The two seams (`_decode_audio` / `_recognize_pcm`) let the round-6 acceptance
tests replay clear / noisy / empty audio with a substitute recognizer when no
real Vosk model is installed. Real-model runs keep the exact same code path.
"""

import base64
import json
import subprocess
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from .providers import ProviderError

_AUDIO_FORMATS = {
    "audio/mp4": "mov", "audio/mpeg": "mp3", "audio/ogg": "ogg",
    "audio/wav": "wav", "audio/webm": "matroska",
}
_RATE = 16_000
_MAX_SECONDS = 60


@lru_cache(maxsize=1)
def _load_model(path: str):
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    try:
        return Model(path)
    except Exception as exc:  # Vosk raises its base Exception when model loading fails.
        raise ProviderError("capability_unavailable", "本地语音模型暂不可用") from exc


def _decode_audio(audio_base64: str, mime: str) -> bytes:
    """Decode and normalize audio to 16 kHz mono PCM. Raises stable error codes."""
    fmt = _AUDIO_FORMATS.get(mime)
    if not fmt:
        raise ProviderError("invalid_audio", "unsupported audio format")
    try:
        from imageio_ffmpeg import get_ffmpeg_exe

        data = base64.b64decode(audio_base64, validate=True)
        with TemporaryDirectory(prefix="mori-voice-") as folder:
            audio = Path(folder) / "clip"
            audio.write_bytes(data)
            result = subprocess.run(
                [get_ffmpeg_exe(), "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe",
                 "-f", fmt, "-i", str(audio), "-map", "0:a:0", "-vn", "-t", str(_MAX_SECONDS + 1),
                 "-ac", "1", "-ar", str(_RATE), "-f", "s16le", "pipe:1"],
                capture_output=True, timeout=8, check=True,
            )
    except (ValueError, subprocess.CalledProcessError) as exc:
        raise ProviderError("invalid_audio", "无法读取录音，请重新录制") from exc
    except (ImportError, OSError, subprocess.TimeoutExpired) as exc:
        raise ProviderError("capability_unavailable", "本地语音识别暂不可用") from exc
    pcm = result.stdout
    if not pcm or len(pcm) > _RATE * 2 * _MAX_SECONDS:
        raise ProviderError("invalid_audio", "录音为空或超过 60 秒")
    return pcm


def _recognize_pcm(pcm: bytes, model_path: str) -> str:
    """Run Vosk on normalized PCM. Simplified Chinese text, spaces removed."""
    try:
        from vosk import KaldiRecognizer

        recognizer = KaldiRecognizer(_load_model(model_path), _RATE)
        pieces = []
        for start in range(0, len(pcm), 8000):
            if recognizer.AcceptWaveform(pcm[start:start + 8000]):
                pieces.append(json.loads(recognizer.Result()).get("text", ""))
        pieces.append(json.loads(recognizer.FinalResult()).get("text", ""))
    except ImportError as exc:
        raise ProviderError("capability_unavailable", "本地语音识别暂不可用") from exc
    except (ValueError, RuntimeError, OSError) as exc:
        raise ProviderError("capability_unavailable", "本地语音模型暂不可用") from exc
    text = "".join(pieces).replace(" ", "")
    if not text:
        raise ProviderError("invalid_audio", "未识别到清晰语音，请重试")
    return text[:4000]


def recognize(path: str, audio_base64: str, mime: str) -> str:
    """Public entry point used by generation.transcribe_audio."""
    return _recognize_pcm(_decode_audio(audio_base64, mime), path)
