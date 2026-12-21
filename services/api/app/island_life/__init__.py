"""R12-01 森屿岛「人生书与记忆」包。

兼容性：原 app/island_life.py 单文件已迁入本包 legacy.py，本模块重导出其全部公开符号，
因此 main.py 的 `from . import island_life` / `island_life.router` / `island_life.initialize()`
以及旧测试 `from app import island_life as IL` 无需改动即可继续工作。

新增：facade 提供 bootstrap / recall / remember / forget（联调约定第一组接口）。
"""
from __future__ import annotations

from . import legacy
from .legacy import (  # noqa: F401 - 兼容旧调用方
    APIRouter,
    DAILY_DIALOGUES,
    DAILY_MODEL_CALLS,
    PRICE_IN_PER_M,
    PRICE_OUT_PER_M,
    RELATION_STATES,
    SCHEMA,
    TOKEN_BUDGET,
    TOKEN_PER_CHAR,
    ZONE,
    ai_diary,
    api_budget,
    api_diary,
    api_facts,
    api_footprint,
    api_locations,
    api_relation,
    api_replay,
    api_usage,
    api_weather,
    footprint,
    initialize,
    locations,
    replay,
    relation_state,
    request_model_budget,
    router,
    sync_facts,
    usage_stats,
    weather_and_growth,
)

# 本组新增模块
from . import facade, importer, schema, store_life  # noqa: F401

__all__ = [
    "router", "initialize", "facade", "importer", "schema", "store_life", "legacy",
]
