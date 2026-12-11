"""可控时钟：所有业务时间都经过这里，方便用固定夹具复核跨日行为。

测试用 `MORI_NOW` 固定“此刻”（ISO 8601，可带 Z 或时区；无时区按 UTC）。
生产不设置该变量时使用系统真实时间。不要把 current time 直接写进业务逻辑。
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = timezone.utc


def _configured() -> datetime | None:
    raw = (os.getenv("MORI_NOW") or "").strip()
    if not raw:
        return None
    text = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        value = datetime.fromisoformat(text)
    except ValueError:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def utc_now() -> datetime:
    return _configured() or datetime.now(UTC)


def now_iso() -> str:
    return utc_now().isoformat(timespec="seconds").replace("+00:00", "Z")


def zone_of(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "Asia/Shanghai")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("Asia/Shanghai")


def local_now(name: str | None) -> datetime:
    return utc_now().astimezone(zone_of(name))


def local_date(name: str | None):
    return local_now(name).date()


def shift_iso(base: datetime, *, days: int = 0, hours: int = 0) -> str:
    return (base + timedelta(days=days, hours=hours)).isoformat(timespec="minutes")


def purge_after_iso(days: int = 30) -> str:
    return (utc_now() + timedelta(days=days)).isoformat(timespec="seconds").replace("+00:00", "Z")


def days_between(start: str, end: str) -> int:
    """两个 ISO 时间字符串之间相差的自然日（按 UTC 截取），用于回收站剩余天数。"""
    def parse(value: str) -> datetime:
        text = value[:-1] + "+00:00" if value.endswith("Z") else value
        return datetime.fromisoformat(text).astimezone(UTC)
    return (parse(end).date() - parse(start).date()).days
