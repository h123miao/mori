"""MORI companion/model service — FastAPI entry point.

Bind to 127.0.0.1 only. The business service (port 8000) is the sole caller;
Android talks to 8000, never here. No authentication here because the endpoint
is internal-only — do NOT expose it to a public interface.

Logs carry only identifiers, counts and result codes: no user text, no API key,
no unmasked health records (round-1 requirement).
"""

from __future__ import annotations

import logging
import platform
from importlib.metadata import PackageNotFoundError, version

import fastapi
import httpx
import pydantic
import uvicorn

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .journal import JournalContent, JournalRequest, generate_journal
from . import __version__, build_date
from .generation import (
    analyze_image,
    generate_book,
    generate_book_chapters,
    generate_life_diary,
    generate_summary,
    generate_turn,
    load_book,
    start_book,
    synthesize_speech,
    transcribe_audio,
)
from .models import (
    BookGenerateRequest,
    BookRequest,
    BookResponse,
    BookStartRequest,
    BookState,
    ErrorResponse,
    LifeDiaryRequest,
    LifeDiaryResponse,
    ModelTestRequest,
    ModelTestResponse,
    SynthesizeRequest,
    SynthesizeResponse,
    SummaryRequest,
    SummaryResponse,
    TranscribeRequest,
    TranscribeResponse,
    TurnRequest,
    TurnResponse,
    VersionResponse,
    VisionAnalyzeRequest,
    VisionAnalyzeResponse,
)
from .providers import GenerationTask, ProviderError, select_provider

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("mori.companion.main")

app = FastAPI(
    title="MORI Companion / Model Service",
    version=__version__,
    docs_url=None,  # internal service: no interactive docs in production
    redoc_url=None,
)


def _error(code: str, message: str, status: int) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


from .island_minds import router as island_minds_router
app.include_router(island_minds_router)

@app.exception_handler(RequestValidationError)
async def validation_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    fields = [str(e.get("loc", ("?",))[-1]) for e in exc.errors()[:5]]
    return _error("validation_error", f"invalid fields: {', '.join(fields)}", 400)


@app.exception_handler(ProviderError)
async def provider_error_handler(_request: Request, exc: ProviderError) -> JSONResponse:
    code = exc.code
    status = 400 if code in {
        "invalid_provider", "missing_api_key", "invalid_persona", "invalid_book_id", "book_not_found",
        "invalid_audio", "capability_unavailable", "book_owner_mismatch", "book_owner_unconfirmed",
    } else 502
    return _error(code, exc.message, status)


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/internal/v1/version", response_model=VersionResponse)
async def version() -> VersionResponse:
    def installed(name: str) -> str:
        try:
            return version(name)
        except PackageNotFoundError:
            return "unknown"

    return VersionResponse(
        service="services/companion",
        version=__version__,
        python=platform.python_version(),
        fastapi=fastapi.__version__,
        pydantic=pydantic.__version__,
        httpx=httpx.__version__,
        uvicorn=uvicorn.__version__,
        build_date=build_date,
    )


@app.post("/internal/v1/turn", response_model=TurnResponse)
def turn(request: TurnRequest) -> TurnResponse:
    logger.info("turn mode=%s usecase_requested=%s", request.mode.value, "classified")
    return generate_turn(request)


@app.post("/internal/v1/life-diary", response_model=LifeDiaryResponse)
def life_diary(request: LifeDiaryRequest) -> LifeDiaryResponse:
    logger.info("life_diary role=%s day=%s day_index=%s", request.role.value, request.day, request.day_index)
    return generate_life_diary(request)


@app.post("/internal/v1/book", response_model=BookResponse)
def book(request: BookRequest) -> BookResponse:
    logger.info("book role=%s max_age=%s", request.role.value, request.max_age)
    return generate_book(request)


@app.post("/internal/v1/book/start", response_model=BookState)
def book_start(request: BookStartRequest) -> BookState:
    logger.info("book_start role=%s max_age=%s target=%s", request.role.value, request.max_age, request.target_chars)
    return start_book(request)


@app.post("/internal/v1/book/generate", response_model=BookState)
def book_generate(request: BookGenerateRequest) -> BookState:
    logger.info("book_generate id=%s max_chapters=%s", request.book_id[:8], request.max_chapters)
    return generate_book_chapters(request)


@app.get("/internal/v1/book/{book_id}", response_model=BookState)
def book_get(book_id: str, owner_user_id: str | None = None) -> BookState:
    return load_book(book_id, owner_user_id)


@app.post("/internal/v1/journal", response_model=JournalContent)
def journal(request: JournalRequest) -> JournalContent:
    return generate_journal(request)


@app.post("/internal/v1/summary", response_model=SummaryResponse)
async def summary(request: SummaryRequest) -> SummaryResponse:
    logger.info("summary kind=%s", request.kind.value)
    return generate_summary(request)


@app.post("/internal/v1/transcribe", response_model=TranscribeResponse)
def transcribe(request: TranscribeRequest) -> TranscribeResponse:
    logger.info("transcribe role=%s mime=%s", request.role.value, request.audio_mime)
    return transcribe_audio(request)


@app.post("/internal/v1/synthesize", response_model=SynthesizeResponse)
def synthesize(request: SynthesizeRequest) -> SynthesizeResponse:
    logger.info("synthesize role=%s chars=%s", request.role.value, len(request.text))
    return synthesize_speech(request)


@app.post("/internal/v1/vision/analyze", response_model=VisionAnalyzeResponse)
def vision_analyze(request: VisionAnalyzeRequest) -> VisionAnalyzeResponse:
    logger.info("vision mime=%s has_text=%s", request.image_mime, bool(request.text))
    return analyze_image(request)


@app.post("/internal/v1/model/test", response_model=ModelTestResponse)
def model_test(request: ModelTestRequest) -> ModelTestResponse:
    """Probe with a minimal no-personal-data message. Never echoes the key."""
    logger.info("model_test role=%s provider=%s", request.role.value, request.provider_config.provider_id.value)
    provider = select_provider(request.provider_config)
    if provider.is_mock:
        return ModelTestResponse(
            role=request.role,
            model_status="mock",
            message="Mock 已测：确定性本地模拟可用；实际提供方待联调。探针无个人信息。",
        )
    # Invalid configuration (missing key / unknown provider) is a 400, not a
    # degraded mock. Only upstream failures degrade.
    provider._require_live(request.provider_config)  # type: ignore[attr-defined]
    try:
        provider.generate(
            GenerationTask(
                task_type="probe",
                system_prompt="You are a connectivity probe. Return only JSON.",
                user_prompt='Reply with JSON: {"status":"ok"}. No personal data.',
                mock_payload={"status": "ok"},
            ),
            request.provider_config,
        )
        return ModelTestResponse(
            role=request.role,
            model_status="live",
            message="Live 探针成功：发送无个人信息的最小请求，连接与 JSON 解析正常。",
        )
    except ProviderError as exc:
        # Per contract: invalid config is a 400; upstream failures degrade to mock.
        if exc.code in {"missing_api_key", "invalid_provider"}:
            raise
        return ModelTestResponse(
            role=request.role,
            model_status="mock",
            message=f"上游失败（{exc.code}），已降级为 mock；未回显任何凭据。实际提供方待联调。",
        )
