"""第 12 轮第三组：时间/空间常量与公开白名单。

所有业务时间统一走 app.clock（可注入 MORI_NOW），本模块不直接取系统时间。
地点与居民资料是「可配置」的：默认值落库后可被 r12_world_places 覆盖。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .. import clock

ZONE = "Asia/Shanghai"
TZ_SUFFIX = "+08:00"

# 居民编号采用附件 JSON 的两位字符串 id，按姓名核验；不按前缀/下标/搭子角色排序。
_RESIDENTS: list[dict[str, Any]] = json.loads(
    (Path(__file__).with_name("residents_public.json")).read_text(encoding="utf-8")
)
RESIDENTS = tuple(_RESIDENTS)
BY_ID: dict[str, dict[str, Any]] = {r["id"]: r for r in RESIDENTS}
RESIDENT_IDS: tuple[str, ...] = tuple(r["id"] for r in RESIDENTS)
# 用户是第 17 位居民，有住所、拜访与公共活动身份；不属于 16 位陌生居民。
USER_RESIDENT_ID = "17"
ALL_RESIDENT_IDS: tuple[str, ...] = RESIDENT_IDS + (USER_RESIDENT_ID,)

REGIONS: tuple[str, ...] = ("晴芽原野", "松果森林", "泡泡水湾", "星眠山谷")
TREE = "森愿树"
REGION_INDEX = {name: i for i, name in enumerate((*REGIONS, TREE))}

# 四区各四位常住居民（按草案 JSON 的区域顺序，不按下标硬编码）。
REGION_RESIDENTS: dict[str, tuple[str, ...]] = {
    region: tuple(r["id"] for r in RESIDENTS if r["region"] == region)
    for region in REGIONS
}

# 地点可配置：开放时间（北京时间 HH:MM）与出行耗时（分钟）。
# 学校/运动场、花房/咖啡馆、码头/餐厅、图书馆/天文台、中心公告栏。
DEFAULT_PLACES: tuple[dict[str, Any], ...] = (
    {"id": "school", "name": "岛民学校", "region": "晴芽原野", "open": "07:30", "close": "20:00", "travel_minutes": 6},
    {"id": "field", "name": "风车运动场", "region": "晴芽原野", "open": "06:00", "close": "22:00", "travel_minutes": 8},
    {"id": "greenhouse", "name": "花房", "region": "松果森林", "open": "09:00", "close": "18:00", "travel_minutes": 10},
    {"id": "cafe", "name": "松果咖啡馆", "region": "松果森林", "open": "10:00", "close": "21:00", "travel_minutes": 9},
    {"id": "pier", "name": "荷叶渡口", "region": "泡泡水湾", "open": "08:00", "close": "19:00", "travel_minutes": 12},
    {"id": "restaurant", "name": "浅水餐厅", "region": "泡泡水湾", "open": "11:00", "close": "21:30", "travel_minutes": 11},
    {"id": "library", "name": "古树星空图书馆", "region": "星眠山谷", "open": "09:00", "close": "23:00", "travel_minutes": 14},
    {"id": "observatory", "name": "星粒天文台", "region": "星眠山谷", "open": "19:00", "close": "23:30", "travel_minutes": 15},
    {"id": "board", "name": "中心公告栏", "region": "森愿树", "open": "00:00", "close": "23:59", "travel_minutes": 4},
)
PLACE_BY_ID: dict[str, dict[str, Any]] = {p["id"]: p for p in DEFAULT_PLACES}

DAILY_EVENT_LIMIT = 32           # 每天全岛后台常规交流上限，允许少用
USER_CHAT_COUNTS_TO_QUOTA = False
SIM_DAYS = (7, 30, 365)
SIM_LIMITS: dict[int, int] = {7: 224, 30: 960, 365: 11680}  # 32*days，不按上限补齐
LIVE_BRANCH = "live"

# 付费预算：未显式设置时付费任务关闭（mode=live 不自动放行）。
DEFAULT_TOKEN_LIMIT = 12000
DEFAULT_MAX_CALLS = 96  # local per-speaker choices, not paid API calls
DEFAULT_MAX_COST_CNY = "0.50"
PRICE_IN_PER_M = 1.0
PRICE_OUT_PER_M = 2.0

WORLD_PREFIX = "r12_world_"


def now() -> datetime:
    return clock.local_now(ZONE)


def day_of(value: datetime | None = None) -> str:
    return (value or now()).date().isoformat()


def at_iso(value: datetime | None = None) -> str:
    """带 +08:00 的北京时间 ISO 时间（秒精度）。"""
    return (value or now()).isoformat(timespec="seconds")


def at_for(day: str, hhmm: str) -> str:
    """把北京时间 YYYY-MM-DD 与 HH:MM 拼成契约要求的 at（+08:00）。"""
    return f"{day}T{hhmm}:00{TZ_SUFFIX}"


def parse_at(value: str) -> datetime:
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=clock.zone_of(ZONE))
    return parsed.astimezone(clock.zone_of(ZONE))


def validate_day(day: str) -> str:
    from datetime import date
    try:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("日期必须是 YYYY-MM-DD") from None
    return day


def public_profile(resident_id: str) -> dict[str, Any] | None:
    """公开白名单档案：只有 stage/text 节点，不含私有原稿与未发生的候选经历。"""
    raw = BY_ID.get(resident_id)
    if raw is None:
        return None
    return {
        "id": raw["id"], "name": raw["name"], "en": raw["en"],
        "species": raw["species"], "region": raw["region"], "home": raw["home"],
        "item": raw["item"], "major": raw["major"], "gender": raw["gender"],
        "birthday": raw["birthday"], "age": raw["age"], "grade": raw["grade"],
        "nodes": [{"stage": n["stage"], "text": n["text"]} for n in raw["nodes"]],
    }


def world_id_of(user_id: str) -> str:
    """world_id 由认证账号派生，客户端不能传入任意他人 user_id。"""
    return f"world-{user_id}"
