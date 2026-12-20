"""第 13 轮：首页热点精选多平台来源扩展。

覆盖多源解析、领域分类、失败隔离、去重、https 原文校验、用户开关、
来源能力清单（含谷歌暂不支持标注）。网络全部 mock，不依赖真实聚合服务。
"""

from __future__ import annotations

import asyncio
from hashlib import sha256

import httpx
import pytest

from app import hotspots
from tests.test_round6 import client, h, make_session


@pytest.fixture(autouse=True)
def disable_network(monkeypatch):
    monkeypatch.delenv("MORI_HOTSPOTS_AUTOSCRAPE", raising=False)
    monkeypatch.delenv("MORI_HOTSPOTS_BASE", raising=False)


def hot_item(title, url, hot="123.4万"):
    return {"title": title, "url": url, "hotValueDesc": hot}


def payload(items, nested=False):
    data = {"data": items} if nested else items
    return {"code": 200, "message": "success", "data": data}


PATH_TO_SOURCE = {
    "/v2/weibo": "微博热搜",
    "/v2/baidu/hot": "百度热搜",
    "/v2/douyin": "抖音热榜",
    "/v2/zhihu": "知乎热榜",
    "/v2/toutiao": "今日头条",
    "/v2/rednote": "小红书",
    "/v2/it-news": "IT之家",
    "/v2/bili": "哔哩哔哩",
}


def test_multi_source_refresh_category_and_visibility(client, monkeypatch):
    headers = h(make_session(client, "热点用户"))

    def resp(path, items, nested=False):
        return httpx.Response(200, json=payload(items, nested))

    replies = {
        "/v2/weibo": resp("/v2/weibo", [
            hot_item("明星演唱会官宣", "https://s.weibo.com/weibo?q=演唱会"),
            hot_item("无效链接", "http://s.weibo.com/x"),          # 非 https 丢弃
            hot_item("钓鱼域名", "https://s.weibo.com@evil.cn/x"),  # host 伪装丢弃
            hot_item("重复标题", "https://weibo.com/a"),
            hot_item("重复标题", "https://weibo.com/b"),          # 同标题去重
        ], nested=True),
        "/v2/douyin": resp("/v2/douyin", [hot_item("新梗挑战", "https://www.douyin.com/hot/1")]),
        "/v2/zhihu": resp("/v2/zhihu", [hot_item("如何看待大模型", "https://www.zhihu.com/question/1")]),
        "/v2/baidu/hot": resp("/v2/baidu/hot", [hot_item("今日要闻", "https://top.baidu.com/board?tab=realtime")]),
        "/v2/toutiao": httpx.Response(500),                       # 失败隔离
        "/v2/rednote": resp("/v2/rednote", [hot_item("周末去哪儿", "https://www.xiaohongshu.com/explore/1")]),
        "/v2/it-news": resp("/v2/it-news", [hot_item("新机发布", "https://www.ithome.com/0/1.htm")]),
        "/v2/bili": resp("/v2/bili", [hot_item("热门视频", "https://www.bilibili.com/video/BV1")]),
    }

    async def respond(self, request):
        assert request.method == "GET" and not request.content
        assert "authorization" not in request.headers and "cookie" not in request.headers
        return replies[request.url.path]

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    counts = asyncio.run(hotspots.refresh())
    assert counts == {
        "微博热搜": 2, "百度热搜": 1, "抖音热榜": 1, "知乎热榜": 1,
        "今日头条": 0, "小红书": 1, "IT之家": 1, "哔哩哔哩": 1,
    }

    items = [t for t in client.get("/v1/topics", headers=headers).json()["items"] if t["source"] == "hotspot"]
    # 微博有效 3 条：演唱会 + 2 条同标题（去重为 1）=> 2 条；今日头条失败不入库。
    assert len(items) == 8
    by_name = {t["source_name"]: t for t in items}
    assert by_name["微博热搜"]["topic"] == "热搜"
    assert by_name["抖音热榜"]["topic"] == "热梗"
    assert by_name["知乎热榜"]["topic"] == "知识"
    assert "今日头条" not in by_name  # 失败来源不产生条目，也不伪装正常
    weibo_titles = {t["title"] for t in items if t["source_name"] == "微博热搜"}
    assert weibo_titles == {"明星演唱会官宣", "重复标题"}  # 同标题去重为 1 条
    assert by_name["微博热搜"]["summary"] == "热度 123.4万"
    assert by_name["微博热搜"]["source_kind"] == "real"
    assert by_name["微博热搜"]["demo"] is False
    for t in items:
        assert t["url"].startswith("https://")
        assert t["id"].startswith("hot_") and t["external_id"].startswith("hot_")

    # 用户关闭外部请求后，外部热点来源不再展示。
    client.post("/v1/topics/settings", json={"external_requests_enabled": False}, headers=headers)
    closed = [t for t in client.get("/v1/topics", headers=headers).json()["items"] if t["source"] == "hotspot"]
    assert not closed


def test_failure_keeps_last_success_and_idempotent(client, monkeypatch):
    headers = h(make_session(client, "隔离用户"))

    def reply(items):
        return httpx.Response(200, json=payload(items))

    replies = {"/v2/weibo": reply([hot_item("保留这条", "https://weibo.com/keep")])}

    async def respond(self, request):
        path = request.url.path
        return replies.get(path, httpx.Response(503))

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    first = asyncio.run(hotspots.refresh())
    assert first["微博热搜"] == 1
    before = [t for t in client.get("/v1/topics", headers=headers).json()["items"] if t["source"] == "hotspot"]

    # 再次抓取同样内容：去重后条数不变，且不重复插入。
    asyncio.run(hotspots.refresh())
    after = [t for t in client.get("/v1/topics", headers=headers).json()["items"] if t["source"] == "hotspot"]
    assert len(after) == len(before) == 1
    assert after[0]["id"] == before[0]["id"]

    # 对端失败：保留上次成功内容，返回 0，不伪装为正常。
    replies["/v2/weibo"] = httpx.Response(502)
    failed = asyncio.run(hotspots.refresh())
    assert failed["微博热搜"] == 0
    kept = [t for t in client.get("/v1/topics", headers=headers).json()["items"] if t["source"] == "hotspot"]
    assert len(kept) == 1 and kept[0]["title"] == "保留这条"


def test_sources_endpoint_marks_google_unsupported(client):
    make_session(client, "来源用户")
    sources = client.get("/v1/hotspots/sources").json()
    names = {s["name"]: s for s in sources}
    assert names["微博热搜"]["supported"] is True
    assert names["抖音热榜"]["category"] == "热梗"
    google = next(s for s in sources if "谷歌" in s["name"])
    assert google["supported"] is False
    assert "手动补录" in google["note"]


def test_scheduler_is_opt_in_and_cancellable(monkeypatch):
    calls = []

    async def refresh():
        calls.append(asyncio.current_task())

    async def exercise():
        async with hotspots.scheduler():
            await asyncio.sleep(0)
        assert not calls
        monkeypatch.setenv("MORI_HOTSPOTS_AUTOSCRAPE", "1")
        monkeypatch.setattr(hotspots, "INTERVAL_SECONDS", 0)
        async with hotspots.scheduler():
            await asyncio.sleep(0)
            assert len(calls) == 1
            await asyncio.sleep(0)
            assert len(calls) == 2
        assert calls[0].cancelled()

    monkeypatch.setattr(hotspots, "refresh", refresh)
    asyncio.run(exercise())
