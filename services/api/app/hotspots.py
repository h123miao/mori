"""多平台公开热榜聚合缓存。

设计约束（延续 RSS 模块的项目原则）：
- 只请求固定的公开聚合端点，不读取用户资料、私聊或密钥作为检索输入。
- 各来源独立抓取、失败隔离，失败时保留上次成功内容，不静默伪装成正常来源。
- 每条保留可访问的 https 原链接与来源名，明确标注领域分类；无合法链接的条目不入库。
- 官方开放平台（微博/百度/抖音/知乎等）均不提供免费无鉴权热搜接口，本模块走
  免费开源聚合 API（60s API，支持自部署）；谷歌趋势无免费无鉴权接口，标注暂不支持。

数据来源为第三方公益聚合服务，稳定性由对端决定；本模块仅负责缓存、溯源与隔离。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from contextlib import asynccontextmanager, suppress
from urllib.parse import urlsplit

import httpx

from . import clock, store

log = logging.getLogger(__name__)

# 聚合端点：默认 60s API v2，可用 MORI_HOTSPOTS_BASE 指向自部署实例。
BASE_URL = "https://60s.viki.moe"
INTERVAL_SECONDS = 30 * 60
MAX_BYTES = 1024 * 1024
MAX_ITEMS_PER_SOURCE = 12

# 平台 → 端点 / 允许的原文 host / 领域分类 / 官方榜单页
# 领域分类跨度：知识、科技、热梗、热搜、娱乐、生活、资讯。
FEEDS: dict[str, dict[str, object]] = {
    "微博热搜": {
        "path": "/v2/weibo",
        "hosts": {"s.weibo.com", "weibo.com", "m.weibo.cn"},
        "category": "热搜",
        "site": "https://s.weibo.com/top/summary",
    },
    "百度热搜": {
        "path": "/v2/baidu/hot",
        "hosts": {"top.baidu.com", "baidu.com", "m.baidu.com"},
        "category": "热搜",
        "site": "https://top.baidu.com/board?tab=realtime",
    },
    "抖音热榜": {
        "path": "/v2/douyin",
        "hosts": {"www.douyin.com", "douyin.com", "m.douyin.com"},
        "category": "热梗",
        "site": "https://www.douyin.com/hot",
    },
    "知乎热榜": {
        "path": "/v2/zhihu",
        "hosts": {"www.zhihu.com", "zhihu.com"},
        "category": "知识",
        "site": "https://www.zhihu.com/hot",
    },
    "今日头条": {
        "path": "/v2/toutiao",
        "hosts": {"www.toutiao.com", "toutiao.com", "m.toutiao.com"},
        "category": "资讯",
        "site": "https://www.toutiao.com/",
    },
    "小红书": {
        "path": "/v2/rednote",
        "hosts": {"www.xiaohongshu.com", "xiaohongshu.com"},
        "category": "生活",
        "site": "https://www.xiaohongshu.com/explore",
    },
    "IT之家": {
        "path": "/v2/it-news",
        "hosts": {"www.ithome.com", "ithome.com"},
        "category": "科技",
        "site": "https://www.ithome.com/",
    },
    "哔哩哔哩": {
        "path": "/v2/bili",
        "hosts": {"www.bilibili.com", "bilibili.com", "m.bilibili.com"},
        "category": "热梗",
        "site": "https://www.bilibili.com/v/popular/all",
    },
}

# 官方无免费无鉴权接口的能力，明确标注，不伪造数据。
UNSUPPORTED_SOURCES = [
    {
        "name": "谷歌趋势（Google Trends）",
        "category": "知识",
        "supported": False,
        "note": "官方无免费无鉴权公开接口；不自动抓取，可在应用内手动补录带原链接的条目。",
    },
    {
        "name": "娱乐明星榜（单独榜单）",
        "category": "娱乐",
        "supported": False,
        "note": "微博热搜/今日头条已覆盖娱乐明星话题；无独立免费无鉴权榜单，不另造数据。",
    },
]


def _base_url() -> str:
    return os.getenv("MORI_HOTSPOTS_BASE", BASE_URL).rstrip("/")


def _clean(value: object) -> str:
    return " ".join(str(value or "").split())


def _extract_items(payload: object) -> list[dict[str, object]]:
    """兼容 60s API 的 data 数组与 data.data 嵌套两种结构。"""
    if not isinstance(payload, dict):
        raise ValueError("响应不是 JSON 对象")
    code = payload.get("code")
    if code not in (200, "200", None):
        raise ValueError(f"聚合端点返回码 {code}")
    data = payload.get("data")
    if isinstance(data, dict):
        data = data.get("data") or data.get("list") or data.get("items")
    if not isinstance(data, list):
        raise ValueError("响应缺少榜单数组")
    return [row for row in data if isinstance(row, dict)]


def _hot_text(row: dict[str, object]) -> str:
    for key in ("hotValueDesc", "hot_desc", "heat", "hotValue", "hot"):
        value = row.get(key)
        if value not in (None, ""):
            text = _clean(value)
            if text:
                return text[:40]
    return ""


def _parse(data: bytes, hosts: set[str]) -> list[dict[str, str]]:
    rows = _extract_items(json.loads(data.decode("utf-8-sig")))
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in rows:
        title = _clean(row.get("title") or row.get("name") or row.get("word"))
        url = _clean(row.get("url") or row.get("link") or row.get("href") or row.get("mobileUrl"))
        if not title or not url or len(url) > 2048 or len(title) > 250:
            continue
        try:
            parsed = urlsplit(url)
            if parsed.scheme != "https" or parsed.netloc not in hosts or parsed.username or parsed.password:
                continue
        except ValueError:
            continue
        if url in seen:
            continue
        seen.add(url)
        hot = _hot_text(row)
        out.append({
            "title": title,
            "url": url,
            "summary": (f"热度 {hot}" if hot else "平台公开热榜条目"),
        })
        if len(out) >= MAX_ITEMS_PER_SOURCE:
            break
    return out


def _save(name: str, data: bytes) -> int:
    cfg = FEEDS[name]
    articles = _parse(data, set(cfg["hosts"]))  # type: ignore[arg-type]
    category = str(cfg["category"])
    fetched = clock.now_iso()
    # 同标题（external_id）去重：标题相同但链接变化时只保留最新一条。
    unique: dict[str, tuple] = {}
    for article in articles:
        digest = hashlib.sha256(article["url"].encode()).hexdigest()[:24]
        topic_id = "hot_" + digest
        external_id = f"hot_{name}_{hashlib.sha256(article['title'].encode()).hexdigest()[:16]}"
        reason = f"{category}公开热榜 · {name}"
        unique[external_id] = (topic_id, external_id, name, fetched, article["title"],
                               article["url"], article["summary"], fetched, category, reason)
    rows = list(unique.values())
    sql = (
        "INSERT INTO topics "
        "(id,external_id,source,source_name,demo,fetched_at,title,url,summary,published_at,topic,reason,source_status) "
        "VALUES (?,?,'hotspot',?,0,?,?,?,?,?,?,?,'ok') "
        "ON CONFLICT(id) DO UPDATE SET title=excluded.title, summary=excluded.summary, "
        "url=excluded.url, published_at=excluded.published_at, fetched_at=excluded.fetched_at, "
        "topic=excluded.topic, external_id=excluded.external_id, source_status=excluded.source_status "
        "WHERE topics.source='hotspot'"
    )
    with store.db() as conn:
        for row in rows:
            # 旧链接（external_id 相同、id 不同）先删除，避免同一热点留下多条。
            conn.execute(
                "DELETE FROM topics WHERE source='hotspot' AND external_id=? AND id<>?",
                (row[1], row[0]),
            )
            conn.execute(sql, row)
    return len(rows)


async def refresh() -> dict[str, int]:
    """各平台独立抓取，失败保留上次成功内容并返回 0，不伪装为正常来源。"""
    counts: dict[str, int] = {}
    headers = {"User-Agent": "MORI-Hotspots/1.0", "Accept": "application/json"}
    base = _base_url()
    async with httpx.AsyncClient(headers=headers, timeout=10, follow_redirects=False) as client:
        for name, cfg in FEEDS.items():
            try:
                body = bytearray()
                url = base + str(cfg["path"])
                async with client.stream("GET", url) as response:
                    response.raise_for_status()
                    async for chunk in response.aiter_bytes():
                        if len(body) + len(chunk) > MAX_BYTES:
                            raise ValueError("热榜内容过大")
                        body.extend(chunk)
                counts[name] = await asyncio.to_thread(_save, name, bytes(body))
            except Exception as exc:
                log.warning("热榜 %s 抓取失败 (%s)", name, type(exc).__name__)
                counts[name] = 0
    return counts


async def _run():
    while True:
        try:
            await refresh()
        except Exception as exc:
            log.warning("热榜初始化失败 (%s)", type(exc).__name__)
        await asyncio.sleep(INTERVAL_SECONDS)


@asynccontextmanager
async def scheduler():
    if os.getenv("MORI_HOTSPOTS_AUTOSCRAPE") != "1":
        yield
        return
    task = asyncio.create_task(_run())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


def sources_out() -> list[dict[str, object]]:
    """供前端展示的来源能力清单：可用来源 + 明确标注暂不支持的来源。"""
    out = []
    for name, cfg in FEEDS.items():
        out.append({
            "name": name,
            "category": cfg["category"],
            "supported": True,
            "site": cfg["site"],
            "note": "第三方免费聚合 API（可自部署），失败时保留上次内容。",
        })
    out.extend(UNSUPPORTED_SOURCES)
    return out
