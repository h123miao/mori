"""固定 RSS 的导入、更新、失败隔离和 API 可见性。"""

import asyncio
from hashlib import sha256

import httpx
import pytest

from app import rss
from tests.test_round6 import client, h, make_session

URL = "https://sspai.com/post/123"


@pytest.fixture(autouse=True)
def disable_network(monkeypatch):
    monkeypatch.delenv("MORI_RSS_AUTOSCRAPE", raising=False)


def item(url=URL, title="初版", date="Fri, 18 Dec 2026 02:48:49 GMT"):
    return (
        f"<item><title>{title}</title><link>{url}</link><pubDate>{date}</pubDate>"
        "<description><![CDATA[一条<b>摘要</b> &amp; 详情<a>查看全文</a>]]></description></item>"
    )


def feed(*items):
    return "<rss><channel>" + "".join(items) + "</channel></rss>"


def test_public_feeds_refresh_and_visibility(client, monkeypatch):
    headers = h(make_session(client, "私密姓名"))
    seen = []
    replies = {
        "sspai.com": httpx.Response(200, text=feed(
            item(), item(), item(date="坏日期"), item("https://sspai.com@other.net/1"),
            item("https://example.org/"), item("javascript:alert(1)"), item("http://sspai.com/"),
        )),
        "www.oschina.net": httpx.Response(200, text=feed(item("https://my.oschina.net/blog/1"))),
    }

    async def respond(self, request):
        seen.append(str(request.url))
        assert request.method == "GET" and not request.content
        assert "authorization" not in request.headers and "cookie" not in request.headers
        return replies[request.url.host]

    def news():
        result = client.get("/v1/topics", headers=headers)
        return [t for t in result.json()["items"] if t["source"] == "rss"]

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    assert asyncio.run(rss.refresh()) == {"少数派": 1, "OSCHINA": 1}
    assert seen == ["https://sspai.com/feed", "https://www.oschina.net/news/rss"]
    assert len(news()) == 2
    article = next(t for t in news() if t["url"] == URL)
    digest = sha256(URL.encode()).hexdigest()
    assert article["id"] == article["external_id"] == "rss_" + digest
    assert article["summary"] == "一条摘要 & 详情" and article["title"] == "初版"
    assert article["published_at"] == "2026-12-18T10:48:49+08:00" and article["fetched_at"]
    assert article["source_kind"] == "real" and article["demo"] is False
    for changes in (
        {"id": "manual", "external_id": None},
        {"source": "demo", "external_id": None},
        {"source": "demo", "id": "manual"},
    ):
        assert client.post("/v1/topics", json={**article, **changes}, headers=headers).status_code == 400

    replies["sspai.com"] = httpx.Response(200, text=feed(item(title="更新")))
    replies["www.oschina.net"] = httpx.Response(302, headers={"Location": "https://example.org"})
    assert asyncio.run(rss.refresh()) == {"少数派": 1, "OSCHINA": 0}
    assert seen[2:] == seen[:2]
    assert len(news()) == 2 and next(t for t in news() if t["id"] == article["id"])["title"] == "更新"

    replies["sspai.com"] = httpx.Response(200, text="<!DOCTYPE rss>" + feed(item()))
    replies["www.oschina.net"] = httpx.Response(200, content=b"x" * (rss.MAX_BYTES + 1))
    assert asyncio.run(rss.refresh()) == {"少数派": 0, "OSCHINA": 0}
    assert len(news()) == 2
    client.post("/v1/topics/settings", json={"external_requests_enabled": False}, headers=headers)
    assert not news()


def test_scheduler_is_opt_in_immediate_periodic_and_cancellable(monkeypatch):
    calls = []

    async def refresh():
        calls.append(asyncio.current_task())

    async def exercise():
        async with rss.scheduler():
            await asyncio.sleep(0)
        assert not calls
        monkeypatch.setenv("MORI_RSS_AUTOSCRAPE", "1")
        assert rss.INTERVAL_SECONDS == 1800
        monkeypatch.setattr(rss, "INTERVAL_SECONDS", 0)
        async with rss.scheduler():
            await asyncio.sleep(0)
            assert len(calls) == 1
            await asyncio.sleep(0)
            assert len(calls) == 2
        assert calls[0].cancelled()

    monkeypatch.setattr(rss, "refresh", refresh)
    asyncio.run(exercise())
