"""服务端公共 RSS 缓存。只请求固定订阅地址，不读取用户资料或客户端参数。"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
from contextlib import asynccontextmanager, suppress
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit
from xml.etree import ElementTree

import httpx

from . import clock, store

log = logging.getLogger(__name__)
FEEDS = {
    "少数派": ("https://sspai.com/feed", {"sspai.com"}),
    "OSCHINA": ("https://www.oschina.net/news/rss", {"www.oschina.net", "my.oschina.net"}),
}
INTERVAL_SECONDS = 30 * 60
MAX_BYTES = 1024 * 1024


class _Summary(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        if data.strip() != "查看全文":
            self.parts.append(data)


def _parse(data: bytes, hosts: set[str]) -> dict[str, tuple]:
    xml = data.decode("utf-8-sig")
    if "<!DOCTYPE" in xml:
        raise ValueError("RSS 不接受外部文档声明")
    items = {}
    for node in ElementTree.fromstring(xml).findall("./channel/item"):
        title = " ".join(node.findtext("title", "").split())
        url = node.findtext("link", "").strip()
        if not title or not url or len(url) > 2048:
            continue
        try:
            link = urlsplit(url)
            if link.scheme != "https" or link.netloc not in hosts:
                continue
            published = parsedate_to_datetime(node.findtext("pubDate", ""))
            if published.tzinfo is None:
                continue
            published = published.astimezone(clock.zone_of("Asia/Shanghai")).isoformat()
            summary = _Summary()
            summary.feed(node.findtext("description", ""))
            summary.close()
        except (ValueError, OverflowError, AssertionError):
            continue
        text = " ".join("".join(summary.parts).split())
        topic_id = "rss_" + hashlib.sha256(url.encode()).hexdigest()
        items[topic_id] = (title[:250], url, (text or title)[:500], published)
    return items


def _save(name: str, data: bytes) -> int:
    items = _parse(data, FEEDS[name][1])
    fetched = clock.now_iso()
    with store.db() as conn:
        conn.executemany(
            "INSERT INTO topics (id,external_id,source,source_name,demo,fetched_at,title,url,summary,published_at) "
            "VALUES (?,?,'rss',?,0,?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET title=excluded.title,summary=excluded.summary,"
            "published_at=excluded.published_at,fetched_at=excluded.fetched_at "
            "WHERE topics.source='rss' AND topics.url=excluded.url",
            [(key, key, name, fetched, *article) for key, article in items.items()],
        )
    return len(items)


async def refresh() -> dict[str, int]:
    """各来源独立写入，失败时保留上次成功抓取的内容。"""
    counts = {}
    headers = {"User-Agent": "MORI-RSS/1.0", "Accept": "application/rss+xml, application/xml, text/xml"}
    async with httpx.AsyncClient(headers=headers, timeout=10, follow_redirects=False) as client:
        for name, (url, _) in FEEDS.items():
            try:
                body = bytearray()
                async with client.stream("GET", url) as response:
                    response.raise_for_status()
                    async for chunk in response.aiter_bytes():
                        if len(body) + len(chunk) > MAX_BYTES:
                            raise ValueError("RSS 内容过大")
                        body.extend(chunk)
                counts[name] = await asyncio.to_thread(_save, name, bytes(body))
            except Exception as exc:
                log.warning("RSS %s 抓取失败 (%s)", name, type(exc).__name__)
                counts[name] = 0
    return counts


async def _run():
    while True:
        try:
            await refresh()
        except Exception as exc:
            log.warning("RSS 初始化失败 (%s)", type(exc).__name__)
        await asyncio.sleep(INTERVAL_SECONDS)


@asynccontextmanager
async def scheduler():
    if os.getenv("MORI_RSS_AUTOSCRAPE") != "1":
        yield
        return
    task = asyncio.create_task(_run())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
