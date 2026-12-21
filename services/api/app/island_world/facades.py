"""第一/二组内部接口的接入点（可注入测试替身）。

约定里的 app.island_life.facade / app.island_minds.facade 在基线尚未交付。
本组：
- 探测真实 facade，存在就用真实实现；
- 缺失时允许「显式注入」局部测试替身（只在本组测试/演练里注入）；
- 正式模式（mode=live）绝不静默回退到假数据：未就绪直接报错并关闭付费任务。
所有结果都标 mode_used，local/测试替身一律算 simulated，不记为真实模型成功。
"""

from __future__ import annotations

import importlib
from typing import Any, Callable

_LIFE_MODULE = "app.island_life.facade"
_MINDS_MODULE = "app.island_minds.facade"

_life_injected: Any | None = None
_minds_injected: Any | None = None
_injection_source: str = "none"


class FacadeUnavailable(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _probe(module_name: str) -> Any | None:
    if (module_name == _LIFE_MODULE and _life_injected is not None) or (module_name == _MINDS_MODULE and _minds_injected is not None):
        return None  # explicitly injected contract tests always use their own fixture
    try:
        return importlib.import_module(module_name)
    except (ImportError, ModuleNotFoundError):
        return None


def set_facades(*, life: Any | None = None, minds: Any | None = None, source: str = "injected") -> None:
    """仅用于本组测试与演练脚本的显式注入；不写进其它组目录。"""
    global _life_injected, _minds_injected, _injection_source
    if life is not None:
        _life_injected = life
    if minds is not None:
        _minds_injected = minds
    _injection_source = source


def clear_facades() -> None:
    global _life_injected, _minds_injected, _injection_source
    _life_injected = None
    _minds_injected = None
    _injection_source = "none"


def probe() -> dict[str, Any]:
    life_real, minds_real = _probe(_LIFE_MODULE), _probe(_MINDS_MODULE)
    return {
        "life_facade": "real" if life_real else "missing",
        "minds_facade": "real" if minds_real else "missing",
        "life_injected": _life_injected is not None,
        "minds_injected": _minds_injected is not None,
        "injection_source": _injection_source,
        "substitutes": [name for name, real, injected in
                        (("app.island_life.facade", life_real, _life_injected),
                         ("app.island_minds.facade", minds_real, _minds_injected))
                        if real is None and injected is not None],
    }


def life_facade(mode: str = "local") -> Any:
    real = _probe(_LIFE_MODULE)
    if real is not None:
        return real
    if _life_injected is not None:
        if mode == "live":
            raise FacadeUnavailable("upstream_missing", "第一组 facade 未交付，正式模式不可用测试替身")
        return _life_injected
    raise FacadeUnavailable("upstream_missing", "第一组 app.island_life.facade 未交付且未注入替身")


def minds_facade(mode: str = "local") -> Any:
    real = _probe(_MINDS_MODULE)
    if real is not None:
        return real
    if _minds_injected is not None:
        if mode == "live":
            raise FacadeUnavailable("upstream_missing", "第二组 facade 未交付，正式模式不可用测试替身")
        return _minds_injected
    raise FacadeUnavailable("upstream_missing", "第二组 app.island_minds.facade 未交付且未注入替身")


def call(fn: Callable[..., Any], payload: dict[str, Any]) -> dict[str, Any]:
    """按约定统一回执 {ok:true,data:{...}}；失败 {ok:false,error:{...}}。"""
    try:
        result = fn(payload)
        if isinstance(result, dict) and "ok" in result:
            return result
        return {"ok": True, "data": result if isinstance(result, dict) else {"result": result}}
    except FacadeUnavailable as exc:
        return {"ok": False, "error": {"code": exc.code, "message": exc.message, "retryable": False}}
    except Exception as exc:  # 不把原始异常 / 密钥 / 私聊 / 健康原文写日志
        return {"ok": False, "error": {"code": "upstream_error",
                                       "message": type(exc).__name__, "retryable": True}}
