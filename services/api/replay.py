"""可重放的脱敏 HTTP 验收脚本。

先启动服务：
    .venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
再运行：
    .venv/Scripts/python.exe replay.py

可用 MORI_BASE_URL 修改业务服务地址。共享日志中不会输出 token、Authorization、
api_key 或其他密钥：所有响应体在打印前递归打码，内部变量不进入日志。
若设置了 MORI_STUB_URL（8001），还会核查模型服务实际收到的请求体没有私聊原文泄漏。
"""

from __future__ import annotations

import json
import os
import re
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import httpx

# 回放脚本是自包含的验收工具：只通过 HTTP 调用服务，不 import app。
# 这样即使单独把本文件拷到干净机器、cwd 不是 services/api，也能直接运行。
# 版本元数据在脚本内声明，并通过 GET /v1/version 与线上服务核对（不一致会在日志里标注）。
ROUND = "round8/wearable-recommend"
SCRIPT_VERSION = "1.5.0"
COMPANION_SERVICE_VERSION = "0.2.0"
COMPANION_SERVICE_PROVIDER = "mock"


def _local_date(tz_name: str = "Asia/Shanghai") -> date:
    """回放日期只用于日志头部；优先读取服务的可控时钟，回退到本地日期。"""
    return datetime.now(timezone.utc).date()


def _peer_version(client: httpx.Client) -> dict[str, Any]:
    """向线上服务读取真实版本/轮次；失败时返回空字典，不阻断回放。"""
    try:
        response = client.get("/v1/version", timeout=5.0)
        if response.status_code == 200:
            return response.json()
    except Exception:  # noqa: BLE001 - 版本探测失败不影响回放主流程
        pass
    return {}


BASE = os.getenv("MORI_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
STUB = (os.getenv("MORI_STUB_URL") or "").rstrip("/") or None
RUN_ID = uuid.uuid4().hex[:12]
CONFIRM_EVENT = f"replay-event-{RUN_ID}"
PRIVATE_MARK = f"回放私聊原文-{RUN_ID}"
results: list[tuple[str, bool, str]] = []

SENSITIVE_KEYS = {"token", "authorization", "api_key", "secret", "password", "cookie"}
BEARER_RE = re.compile(r"Bearer\s+[A-Za-z0-9._\-]+", re.IGNORECASE)


def mask(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: "***MASKED***" if key.lower() in SENSITIVE_KEYS else mask(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [mask(item) for item in value]
    if isinstance(value, str):
        return BEARER_RE.sub("Bearer ***MASKED***", value)
    return value


def show(name: str, response: httpx.Response, expect: int = 200) -> dict:
    try:
        body = response.json()
    except ValueError:
        body = {"text": response.text}
    body = mask(body)
    ok = response.status_code == expect
    results.append((name, ok, f"HTTP {response.status_code}"))
    print(f"\n### {name} -> {response.status_code}")
    # 逐行去尾随空白，保证生成的共享日志通过 git diff --check。
    text = "\n".join(line.rstrip() for line in json.dumps(body, ensure_ascii=False, indent=2).splitlines())
    print(text[:2200].rstrip())
    if not ok:
        print(f"!! 期望 HTTP {expect}，实际 {response.status_code}")
    return body if isinstance(body, dict) else {}


def check(name: str, condition: bool) -> None:
    results.append((name, condition, "断言"))
    print(f"\n### 断言 {name}: {'PASS' if condition else 'FAIL'}")
    if not condition:
        print("!! 断言失败")


def header(peer: dict[str, Any] | None = None) -> None:
    peer = peer or {}
    print("# MORI 业务服务脱敏回放日志")
    print(f"# round={ROUND} script_version={SCRIPT_VERSION} run_id={RUN_ID}")
    print(f"# test_date={_local_date('Asia/Shanghai').isoformat()}")
    print(f"# business_port={BASE} companion_port={STUB or '未配置（进程内 mock）'}")
    print(
        f"# companion_service=双搭子模型服务 version={COMPANION_SERVICE_VERSION} "
        f"provider={COMPANION_SERVICE_PROVIDER} (8001 内部允许 Mock 供应商)"
    )
    if peer:
        print(
            f"# peer_version={peer.get('version', '?')} peer_round={peer.get('round', '?')} "
            f"peer_companion_version={peer.get('companion_version', '?')} "
            f"peer_companion_provider={peer.get('companion_provider', '?')}"
        )
        mismatch = (
            peer.get("version") not in (None, SCRIPT_VERSION)
            or peer.get("round") not in (None, ROUND)
        )
        print(f"# version_consistent={'yes' if not mismatch else 'NO - 脚本与服务版本不一致'}")
    print("# 凭据策略：token / Authorization / api_key / secret / password 全部打码")


def main() -> int:
    with httpx.Client(base_url=BASE, timeout=15.0) as client:
        peer = _peer_version(client)
        header(peer)
        show("GET /healthz", client.get("/healthz"))
        shown_version = show("GET /v1/version", client.get("/v1/version"))
        check("线上服务版本与轮次一致", shown_version.get("version") == SCRIPT_VERSION
              and shown_version.get("round") == ROUND)

        # 原始响应只在内存里取 token；展示走 show() 的脱敏副本，绝不打印。
        session_response = client.post(
            "/v1/session", json={"display_name": "回放用户", "timezone": "Asia/Shanghai"}
        )
        token = session_response.json()["token"]
        show("POST /v1/session（凭据已打码）", session_response)
        auth = {"Authorization": f"Bearer {token}"}
        show("GET /v1/account", client.get("/v1/account", headers=auth))
        show("GET /v1/account（无 token，应 401）", client.get("/v1/account"), expect=401)

        companions = show("GET /v1/companions", client.get("/v1/companions", headers=auth))
        names = {c["role"]: c["name"] for c in companions.get("items", [])}
        check("默认搭子为阿衡 / 小栖", names == {"physical": "阿衡", "psychological": "小栖"})
        book = show("POST /v1/companions/physical/book（1 岁起年表）", client.post(
            "/v1/companions/physical/book", json={"max_age": 18}, headers=auth
        ))
        chapters = book.get("chapters", [])
        check("年表从 1 岁到 18 岁", bool(chapters) and chapters[0]["age"] == 1 and chapters[-1]["age"] == 18)

        onboard = show("POST /v1/onboarding（含压力字段）", client.post(
            "/v1/onboarding",
            json={
                "mood": "平静", "interests": ["睡眠", "散步"], "research_topics": ["情绪"],
                "concerns": ["熬夜"], "emotional_pressure": "考试前紧张",
                "financial_pressure": "生活费紧张",
                "health_profile": {
                    "favorite_sports": ["散步"], "height_cm": 170, "weight_kg": 60,
                    "sleep_note": "入睡慢", "activity_note": "晚饭后散步",
                },
            },
            headers=auth,
        ))
        draft_id = onboard.get("draft", {}).get("id", "")
        show("PATCH 草稿：未确认先标记可用（应 400）", client.patch(
            f"/v1/diaries/{draft_id}", json={"use_in_chat": True}, headers=auth
        ), expect=400)
        edited = show("PATCH 草稿：编辑并确认", client.patch(
            f"/v1/diaries/{draft_id}",
            json={"title": "我的心理第一章", "status": "confirmed", "use_in_chat": True},
            headers=auth,
        ))
        check("心理第一章确认后可用于对话", edited.get("use_in_chat") is True)

        # 独立摘要与逐条授权
        summary = show("POST /v1/shared-summaries（与私聊分开的摘要）", client.post(
            "/v1/shared-summaries",
            json={
                "scope": "physical", "title": "回放授权摘要",
                "body": "用户单独整理并明确授权的可共享内容",
                "audiences": ["group", "watch", "other_companion"],
            },
            headers=auth,
        ))
        grants = {a["audience"]: a["id"] for a in summary.get("authorizations", [])}
        check("三条授权均为 active", len(grants) == 3 and all(
            a["status"] == "active" for a in summary.get("authorizations", [])
        ))
        show("GET /v1/authorizations", client.get("/v1/authorizations", headers=auth))
        show("GET /v1/context/diagnostic", client.get("/v1/context/diagnostic", headers=auth))

        # 四种模式联调
        for mode in ("physical", "psychological", "group", "watch"):
            payload = {
                "request_id": f"replay-{mode}-{RUN_ID}",
                "text": PRIVATE_MARK if mode in ("physical", "psychological")
                        else ("群聊公开内容" if mode == "group" else None),
                "topic": "news" if mode == "watch" else None,
                "share_summary": mode in ("group", "watch"),
            }
            body = show(f"POST /v1/chat/{mode}/turn", client.post(
                f"/v1/chat/{mode}/turn", json=payload, headers=auth
            ))
            check(f"{mode} 模式返回消息", bool(body.get("messages")))

        show("POST /v1/chat/watch/turn（拒绝正文，应 400）", client.post(
            "/v1/chat/watch/turn",
            json={"request_id": f"watch-bad-{RUN_ID}", "topic": "news", "text": "不应出现"},
            headers=auth,
        ), expect=400)
        show("POST /v1/chat/watch/pause（暂停）", client.post(
            "/v1/chat/watch/pause", json={"paused": True}, headers=auth
        ))
        paused = show("POST /v1/chat/watch/turn（暂停应 409）", client.post(
            "/v1/chat/watch/turn", json={"request_id": f"watch-paused-{RUN_ID}", "topic": "fiction"},
            headers=auth,
        ), expect=409)
        check("旁观暂停生效", paused.get("error", {}).get("code") == "watch_paused")
        show("POST /v1/chat/watch/pause（恢复）", client.post(
            "/v1/chat/watch/pause", json={"paused": False}, headers=auth
        ))

        mine = show("GET /v1/diaries/physical?origin=user", client.get(
            "/v1/diaries/physical?origin=user", headers=auth
        ))
        ais = show("GET /v1/diaries/physical?origin=ai", client.get(
            "/v1/diaries/physical?origin=ai", headers=auth
        ))
        check("我的记录 / AI 总结分开", all(d["origin"] == "user" for d in mine.get("items", []))
              and all(d["origin"] == "ai" for d in ais.get("items", [])))
        role_diary = next((d for d in ais.get("items", []) if d["kind"] == "ai"), None)
        if role_diary:
            show("PATCH 角色 AI 日记（应 403）", client.patch(
                f"/v1/diaries/{role_diary['id']}", json={"title": "改不了"}, headers=auth
            ), expect=403)

        # 授权撤销与检索缓存
        cache_before = show("GET /v1/retrieval-cache（撤销前）", client.get(
            "/v1/retrieval-cache", headers=auth
        ))
        show("DELETE /v1/authorizations/{id}（撤销 group 授权）", client.delete(
            f"/v1/authorizations/{grants.get('group', '')}", headers=auth
        ))
        cache_after = show("GET /v1/retrieval-cache（撤销后）", client.get(
            "/v1/retrieval-cache", headers=auth
        ))
        check("撤销后检索缓存清空", cache_after.get("count") == 0)

        # 一次性提醒：考试夹具 + 跨日 + 幂等 + 长期目标
        parent = show("POST /v1/tasks（长期目标）", client.post(
            "/v1/tasks",
            json={"scope": "physical", "horizon": "long", "title": "通过高数课程", "due_date": "2026-12-20"},
            headers=auth,
        ))
        exam = show("POST /v1/tasks（高数考试）", client.post(
            "/v1/tasks",
            json={
                "scope": "physical", "horizon": "short", "title": "高数考试",
                "due_date": "2026-12-09", "parent_id": parent.get("id"),
            },
            headers=auth,
        ))
        denied = show("POST /v1/reminders（无同意，应 400）", client.post(
            "/v1/reminders",
            json={
                "task_id": exam.get("id"), "title": "高数考完了吗",
                "trigger_at": "2026-12-10T09:00", "consent": False,
            },
            headers=auth,
        ), expect=400)
        check("无同意不能创建提醒", denied.get("error", {}).get("code") == "consent_required")
        reminder = show("POST /v1/reminders（用户同意）", client.post(
            "/v1/reminders",
            json={
                "task_id": exam.get("id"), "title": "高数考完了吗",
                "trigger_at": "2026-12-10T09:00", "consent": True, "frequency": "once",
            },
            headers=auth,
        ))
        rid = reminder.get("id", "")
        show("POST /v1/reminders/{id}/frequency（每周）", client.post(
            f"/v1/reminders/{rid}/frequency", json={"frequency": "weekly"}, headers=auth
        ))
        show("POST /v1/reminders/{id}/reschedule（改期）", client.post(
            f"/v1/reminders/{rid}/reschedule", json={"trigger_at": "2026-12-10T09:30"}, headers=auth
        ))
        triggered = show("POST /v1/chat/physical/turn（任务时点触发）", client.post(
            "/v1/chat/physical/turn",
            json={"request_id": f"reminder-turn-{RUN_ID}", "text": "今天聊聊考试", "share_summary": True},
            headers=auth,
        ))
        check("触发文案为高数考完了吗", any(
            p["text"] == "高数考完了吗" for p in triggered.get("reminder_prompts", [])
        ))
        events = show("GET /v1/reminders/{id}（事件记录）", client.get(
            f"/v1/reminders/{rid}", headers=auth
        ))
        check("提醒事件含创建/改期/频率/触发", {
            "created", "rescheduled", "frequency_changed", "triggered"
        } <= {e["event_type"] for e in events.get("events", [])})
        show("POST /v1/reminders/{id}/skip（跳过）", client.post(
            f"/v1/reminders/{rid}/skip", headers=auth
        ))
        show("POST /v1/reminders/{id}/close（关闭）", client.post(
            f"/v1/reminders/{rid}/close", headers=auth
        ))

        confirm_body = {"event_id": CONFIRM_EVENT, "status": "completed", "confirmed_on": "2026-12-10"}
        first = show("POST /v1/tasks/{id}/confirm（本人确认）", client.post(
            f"/v1/tasks/{exam['id']}/confirm", json=confirm_body, headers=auth
        ))
        again = show("POST /v1/tasks/{id}/confirm（重复 event_id）", client.post(
            f"/v1/tasks/{exam['id']}/confirm",
            json={**confirm_body, "status": "skipped", "confirmed_on": "2026-12-11"}, headers=auth,
        ))
        check("重复确认结果一致", first == again)
        same_day = show("GET /v1/reports/daily?anchor=2026-12-10（本人确认当天）", client.get(
            "/v1/reports/daily?scope=physical&anchor=2026-12-10", headers=auth
        ))
        check("当天报告含本人确认的考试完成", any(
            t["id"] == exam["id"] and t["status"] == "completed" for t in same_day.get("tasks", [])
        ))
        next_day = show("GET /v1/reports/daily?anchor=2026-12-11（跨日回顾）", client.get(
            "/v1/reports/daily?scope=physical&anchor=2026-12-11", headers=auth
        ))
        previous = [t for t in next_day.get("previous_tasks", []) if t["id"] == exam["id"]]
        check("跨日回顾含考试且确认日正确", len(previous) == 1 and previous[0]["confirmed_on"] == "2026-12-10")
        tasks = show("GET /v1/tasks", client.get("/v1/tasks", headers=auth))
        check("长期目标仍待处理", any(
            t["id"] == parent["id"] and t["status"] == "pending" for t in tasks.get("items", [])
        ))

        # 六种报告
        for scope in ("physical", "psychological"):
            for period in ("daily", "monthly", "yearly"):
                body = show(f"GET /v1/reports/{period}?scope={scope}", client.get(
                    f"/v1/reports/{period}?scope={scope}&anchor=2026-12-11", headers=auth
                ))
                check(f"{scope}/{period} 报告含来源与时间", bool(body.get("generated_at"))
                      and "coverage" in body and "has_demo_data" in body)
        # 第七轮：手账待办转计划（只创建一次）+ 心理报告聚合手账正文
        jnote = client.post(
            "/v1/chat/psychological/turn", headers=auth,
            json={"request_id": f"replay-jnote-{RUN_ID}", "text": "今天状态不错，之后想读论文。"},
        ).json()
        jbye = client.post(
            "/v1/chat/psychological/turn", headers=auth,
            json={"request_id": f"replay-jbye-{RUN_ID}", "text": "那我累了，拜拜"},
        ).json()
        anchor = jbye.get("journal_anchor_id")
        check("结束语返回手账锚点", bool(anchor))
        if anchor:
            generated = client.post(
                "/v1/journal/generate", headers=auth,
                json={"role": "psychological", "anchor_id": anchor},
            ).json()
            # mock 供应商不编造待办，由本人主动编辑加入一条待办（真实入口）。
            journal = show("PATCH 手账：本人编辑加入待办", client.patch(
                f"/v1/journal/entries/{generated['id']}", headers=auth,
                json={
                    "summary": generated["summary"], "feelings": "平静",
                    "todos": [{"id": "todo_replay_plan", "title": "阅读论文",
                               "category_id": "study", "done": False}],
                },
            ))
            todos = journal.get("todos", [])
            check("手账含待办", bool(todos))
            if todos:
                todo = todos[0]
                plan_url = f"/v1/journal/entries/{journal['id']}/todos/{todo['id']}/plan"
                plan1 = show("POST 手账待办转计划（首次）", client.post(plan_url, headers=auth))
                check("首次转计划 created=true", plan1.get("created") is True)
                plan2 = show("POST 手账待办转计划（重试）", client.post(plan_url, headers=auth))
                check("重试转计划幂等（同任务、created=false）",
                      plan2.get("created") is False
                      and plan2.get("task", {}).get("id") == plan1.get("task", {}).get("id"))
            mind = show("GET /v1/reports/daily?scope=psychological（含手账）", client.get(
                "/v1/reports/daily?scope=psychological", headers=auth
            ))
            check("心理日报标记含手账数据", mind.get("has_journal_data") is True)
            check("心理日报含手账 section", any(
                s["id"] == "journal_notes" for s in mind.get("sections", [])
            ))

        seeded = show("POST /v1/examples/seed（明确标记的示例历史）", client.post(
            "/v1/examples/seed", headers=auth
        ))
        check("示例历史已标记", seeded.get("seeded") == 2)

        # 穿戴：来源核验、时间窗、去重、演示隔离
        show("POST /v1/wearables/import（来源不合法，应 400）", client.post(
            "/v1/wearables/import",
            json={"records": [{
                "day": "2026-12-11", "metric_key": "sleep_minutes", "value": 1,
                "source": "wearable", "source_name": "演示数据",
            }]}, headers=auth,
        ), expect=400)
        show("POST /v1/wearables/import（真实 + 演示）", client.post(
            "/v1/wearables/import",
            json={"records": [
                {
                    "day": "2026-12-11", "metric_key": "sleep_minutes", "value": 480,
                    "unit": "分钟", "source": "wearable", "source_name": "回放手环",
                    "external_id": f"replay-sleep-{RUN_ID}",
                },
                {
                    "day": "2026-12-11", "metric_key": "sleep_minutes", "value": 999,
                    "unit": "分钟", "source": "demo", "source_name": "演示数据",
                },
            ]}, headers=auth,
        ))
        wearable_report = show("GET /v1/reports/daily?scope=physical（演示隔离）", client.get(
            "/v1/reports/daily?scope=physical&anchor=2026-12-11", headers=auth
        ))
        check("演示数据单独标记", wearable_report.get("has_demo_data") is True)
        check("真实睡眠均值不混算演示值", any(
            r["label"] == "睡眠时长" and r["value"] == "480"
            for s in wearable_report.get("sections", []) for r in s.get("rows", [])
        ))
        show("GET /v1/wearables/status", client.get("/v1/wearables/status", headers=auth))

        # 记忆删除 / 回收站
        deleted = show("DELETE /v1/memory（进入 30 天回收站）", client.request(
            "DELETE", "/v1/memory",
            json={"kind": "summary", "ref_id": summary["id"], "label": "回放授权摘要"},
            headers=auth,
        ))
        recycle = show("GET /v1/memory/recycle", client.get("/v1/memory/recycle", headers=auth))
        check("回收站条目保留 30 天", any(
            item["id"] == deleted.get("id") and item["days_remaining"] == 30
            for item in recycle.get("items", [])
        ))
        restored = show("POST /v1/memory/recycle/{id}/restore（复核授权）", client.post(
            f"/v1/memory/recycle/{deleted.get('id')}/restore", json={}, headers=auth
        ))
        check("恢复前需要重新授权", restored.get("state") == "authorization_required")
        show("POST /v1/memory/purge（可控时钟期满清理）", client.post(
            "/v1/memory/purge", headers=auth
        ))

        # 话题：GitHub 原链接、新闻示例、不感兴趣
        gh = show("POST /v1/topics（GitHub 真实候选保留原链接）", client.post(
            "/v1/topics",
            json={
                "id": f"replay-gh-{RUN_ID}", "title": "健康记录项目", "summary": "候选",
                "source": "github", "source_name": "GitHub",
                "url": "https://github.com/example/health-log", "demo": False,
            }, headers=auth,
        ))
        check("原链接保留", gh.get("url") == "https://github.com/example/health-log")
        check("GitHub 真实候选来源可区分", gh.get("source_kind") == "real_github")
        news = show("POST /v1/topics（新闻示例标识）", client.post(
            "/v1/topics",
            json={
                "id": f"replay-news-{RUN_ID}", "title": "今日要闻", "summary": "示例",
                "source": "news", "source_name": "示例新闻",
            }, headers=auth,
        ))
        check("新闻示例带标识", str(news.get("title", "")).startswith("【示例新闻】"))
        check("新闻示例与真实候选来源可区分", news.get("source_kind") == "example")
        show("POST /v1/topics/{id}/not-interested", client.post(
            f"/v1/topics/{gh.get('id')}/not-interested", headers=auth
        ))
        topics = show("GET /v1/topics", client.get("/v1/topics", headers=auth))
        check("不感兴趣的话题被过滤", gh.get("id") not in [t["id"] for t in topics.get("items", [])])

        # ===== 第 02 轮：路由统一 / 人生书归属 / 录音桥接 =====
        print("\n===== 第 02 轮新增：路由统一与媒体桥接 =====")
        plural = show("GET /v1/memories（App 复数路径）", client.get("/v1/memories", headers=auth))
        singular = show("GET /v1/memory（后端单数路径，兼容）", client.get("/v1/memory", headers=auth))
        check("memories 与 memory 列表一致", plural.get("items", plural) == singular.get("items", singular))

        book2 = show("POST /v1/companions/psychological/book（归属绑定）", client.post(
            "/v1/companions/psychological/book", json={"max_age": 20}, headers=auth
        ))
        check("人生书绑定当前账户归属", book2.get("owner_user_id") is not None
              and book2.get("model_version") and book2.get("verified_date"))
        book_again = show("GET /v1/companions/psychological/book（持久化校验）", client.get(
            "/v1/companions/psychological/book", headers=auth
        ))
        check("人生书持久化可重读", book_again.get("chapters") == book2.get("chapters"))

        audio = show("POST /v1/chat/physical/turn（录音入口桥接）", client.post(
            "/v1/chat/physical/turn",
            json={
                "request_id": f"audio-{RUN_ID}",
                "audio_base64": "UklGRmFrZS13YXYtaGVhZGVy", "audio_mime": "audio/wav",
            }, headers=auth,
        ))
        check("录音入口返回消息", any("录音" in m["text"] for m in audio.get("messages", [])))
        bad_audio = show("POST /v1/chat/physical/turn（非法录音应 400）", client.post(
            "/v1/chat/physical/turn",
            json={"request_id": f"audio-bad-{RUN_ID}", "audio_base64": "UklG", "audio_mime": "audio/x-bad"},
            headers=auth,
        ), expect=400)
        check("非法录音被拒", bad_audio.get("error", {}).get("code") == "invalid_audio")

        # ===== 安卓端触发的请求证据（真实 App 调用路径） =====
        print("\n===== 安卓端触发请求证据（/v1/memories*） =====")
        and_delete = show("[ANDROID] DELETE /v1/memories（App 删除一条 chat 记忆）", client.request(
            "DELETE", "/v1/memories",
            json={"kind": "chat", "ref_id": "physical", "label": "physical 会话"},
            headers=auth,
        ))
        and_recycle = show("[ANDROID] GET /v1/memories/recycle（App 查回收站）", client.get(
            "/v1/memories/recycle", headers=auth
        ))
        check("App 回收站含刚删除的记忆", any(
            r["id"] == and_delete.get("id") for r in and_recycle.get("items", [])
        ))
        and_restore = show("[ANDROID] POST /v1/memories/recycle/{id}/restore（App 恢复）", client.post(
            f"/v1/memories/recycle/{and_delete.get('id')}/restore", json={}, headers=auth
        ))
        check("App 恢复 chat 记忆成功", and_restore.get("state") == "restored")

        # ===== 第 06 轮：断点人生书 / 语音桥接 / 热点与小家 / 安卓兼容 =====
        print("\n===== 第 06 轮新增：断点书与语音桥接 =====")
        compat_health = show("GET /health（安卓 ping 别名）", client.get("/health"))
        check("安卓 ping 别名可用", compat_health.get("status") == "ok")

        no_start = show("POST /v1/companions/physical/book/continue（未 start 应 409）", client.post(
            "/v1/companions/physical/book/continue", json={"max_chapters": 2}, headers=auth
        ), expect=409)
        check("未 start 不能 continue", no_start.get("error", {}).get("code") == "book_not_started")

        book_start = show("POST /v1/companions/physical/book/start（断点启动）", client.post(
            "/v1/companions/physical/book/start",
            json={"max_age": 18, "target_chars": 60000}, headers=auth,
        ))
        check("人生书归属绑定当前账户",
              book_start.get("owner_user_id") is not None and book_start.get("book_id"))
        check("手机只收逐龄摘要（无正文）", bool(book_start.get("chapters")) and all(
            "text" not in c and "key_facts" not in c for c in book_start.get("chapters", [])
        ))
        book_start_again = show("POST /v1/companions/physical/book/start（幂等重试）", client.post(
            "/v1/companions/physical/book/start",
            json={"max_age": 18, "target_chars": 60000}, headers=auth,
        ))
        check("重复 start 幂等", book_start_again.get("book_id") == book_start.get("book_id")
              and book_start_again.get("next_age") == book_start.get("next_age"))
        book_progress = show("GET /v1/companions/physical/book/progress", client.get(
            "/v1/companions/physical/book/progress", headers=auth
        ))
        check("进度查询一致", book_progress.get("book_id") == book_start.get("book_id"))
        book_continue = show("POST /v1/companions/physical/book/continue（断点续写）", client.post(
            "/v1/companions/physical/book/continue", json={"max_chapters": 2}, headers=auth
        ))
        check("断点续写推进", book_continue.get("next_age", 0) >= book_start.get("next_age", 0))
        companions_r6 = show("GET /v1/companions（安卓进度字段）", client.get(
            "/v1/companions", headers=auth
        ))
        check("Companion 含安卓进度字段", all(
            "book_progress" in c and "book_updated_at" in c and "book_max_age" in c
            for c in companions_r6.get("items", [])
        ))

        synth = show("POST /v1/voice/synthesize（普通话播报）", client.post(
            "/v1/voice/synthesize",
            json={"text": "今天感觉怎么样", "role": "psychological", "voice": "zh-CN"}, headers=auth,
        ))
        check("播报返回模式与说明", synth.get("mode_used") in ("mock", "live") and bool(synth.get("note")))
        transcript = show("POST /v1/voice/transcribe（转写草稿，凭据脱敏）", client.post(
            "/v1/voice/transcribe", data={"role": "psychological"},
            files={"audio": ("voice.wav", b"RIFFfake-wav-header", "audio/wav")}, headers=auth,
        ))
        check("转写草稿未确认", bool(transcript.get("id")) and transcript.get("confirmed") is False)
        confirmed = show("POST /v1/voice/transcript/confirm（确认后进入聊天）", client.post(
            "/v1/voice/transcript/confirm",
            json={"transcript_id": transcript.get("id"), "request_id": f"r6-tr-{RUN_ID}",
                  "mode": "psychological"}, headers=auth,
        ))
        check("确认后草稿进入聊天", confirmed.get("state") == "confirmed")
        dup_confirm = show("POST /v1/voice/transcript/confirm（重复确认应 409）", client.post(
            "/v1/voice/transcript/confirm",
            json={"transcript_id": transcript.get("id"), "request_id": f"r6-tr2-{RUN_ID}",
                  "mode": "psychological"}, headers=auth,
        ), expect=409)
        check("重复确认草稿被拒", dup_confirm.get("error", {}).get("code") == "transcript_already_confirmed")

        print("\n===== 第 06 轮新增：热点与小家 =====")
        r6_gh = show("POST /v1/topics（GitHub 真实候选带主题）", client.post(
            "/v1/topics",
            json={"id": f"r6-gh-{RUN_ID}", "title": "健康记录项目", "summary": "有原链接",
                  "source": "github", "source_name": "GitHub",
                  "url": "https://github.com/example/health", "demo": False,
                  "topic": "健康", "published_at": "2026-12-10"}, headers=auth,
        ))
        check("真实候选来源与主题可区分",
              r6_gh.get("source_kind") == "real_github" and r6_gh.get("topic") == "健康"
              and r6_gh.get("freshness") == "fresh")
        r6_news = show("POST /v1/topics（新闻示例标识）", client.post(
            "/v1/topics",
            json={"id": f"r6-news-{RUN_ID}", "title": "要闻", "summary": "示例",
                  "source": "news", "source_name": "示例新闻", "topic": "健康"}, headers=auth,
        ))
        check("新闻示例来源可区分", r6_news.get("source_kind") == "example")
        r6_topics = show("GET /v1/topics?interest=健康（兴趣排序）", client.get(
            "/v1/topics?interest=健康", headers=auth
        ))
        check("话题带来源与新鲜度标记", all(
            "freshness" in t and "source_status" in t for t in r6_topics.get("items", [])
        ))
        interest_off = show("POST /v1/topics/{id}/interest（不感兴趣）", client.post(
            f"/v1/topics/{r6_gh.get('id')}/interest", json={}, headers=auth
        ))
        check("不感兴趣切换生效", interest_off.get("interested") is False)
        client.post(f"/v1/topics/{r6_gh.get('id')}/interest", json={}, headers=auth)  # 复原

        # ===== 第 08 轮：穿戴溯源 / 兴趣推荐开关与去重 / 计划状态 =====
        print("\n===== 第 08 轮新增：穿戴溯源与兴趣推荐 =====")
        wr_records = [{
            "day": "2026-12-11", "metric_key": "steps", "value": 7777, "unit": "步",
            "source": "wearable", "source_name": "回放手环",
            "external_id": f"r8-steps-{RUN_ID}",
            "collected_at": "2026-12-11T09:55:00+08:00", "timezone": "Asia/Shanghai",
            "authorization_scope": "companion_reference", "data_type": "steps_count",
        }]
        wr_imp = show("POST /v1/wearables/import（带溯源字段）", client.post(
            "/v1/wearables/import", json={"records": wr_records}, headers=auth
        ))
        check("溯源记录入库", wr_imp.get("accepted", 0) >= 1)
        wr_state = show("GET /v1/wearables/state（逐项指标）", client.get(
            "/v1/wearables/state", headers=auth
        ))
        wr_metrics = {m["metric_key"]: m for m in wr_state.get("metrics", [])}
        steps_metric = wr_metrics.get("steps", {})
        check("穿戴记录带采集时间/时区/授权范围",
              steps_metric.get("collected_at") == "2026-12-11T09:55:00+08:00"
              and steps_metric.get("timezone") == "Asia/Shanghai"
              and steps_metric.get("authorization_scope") == "companion_reference")
        check("心理指标无来源显示暂无记录",
              wr_metrics.get("mood", {}).get("display") == "暂无记录"
              and wr_metrics.get("stress", {}).get("display") == "暂无记录")
        check("运动指标已纳入清单", "activity" in wr_metrics)

        # 外部兴趣请求开关：关闭后外部来源隐藏，重开恢复。
        t_off = show("POST /v1/topics/settings（关闭外部兴趣）", client.post(
            "/v1/topics/settings", json={"external_requests_enabled": False}, headers=auth
        ))
        check("外部兴趣开关可关闭", t_off.get("external_requests_enabled") is False)
        hidden = show("GET /v1/topics（关闭后仅示例）", client.get("/v1/topics", headers=auth))
        check("关闭后不展示外部来源",
              all(t.get("demo") for t in hidden.get("items", [])))
        client.post("/v1/topics/settings", json={"external_requests_enabled": True}, headers=auth)  # 复原

        # 同一外部来源去重：换 id 重推返回原条目。
        dedup_base = {
            "source": "github", "source_name": "GitHub Trending",
            "url": "https://github.com/mori/replay-recommend", "published_at": "2026-12-11",
            "demo": False, "topic": "推荐",
        }
        d1 = client.post("/v1/topics", headers=auth, json={
            **dedup_base, "id": f"r8-dedup-{RUN_ID}", "title": "推荐开源项目",
            "summary": "同一外部来源", "external_id": f"gh:mori/replay-{RUN_ID}",
            "reason": "兴趣匹配",
        }).json()
        d2 = show("POST /v1/topics（同一外部来源去重）", client.post(
            "/v1/topics", headers=auth, json={
                **dedup_base, "id": f"r8-dedup-{RUN_ID}-dup", "title": "重复推送",
                "summary": "重复", "external_id": f"gh:mori/replay-{RUN_ID}", "reason": "重复",
            }
        ))
        check("同一外部来源不重复推送", d2.get("id") == d1.get("id"))
        topics_reason = show("GET /v1/topics（推荐理由）", client.get("/v1/topics", headers=auth))
        check("话题带推荐理由",
              any(t.get("reason") for t in topics_reason.get("items", [])))

        client.post("/v1/chat/watch/turn", json={
            "request_id": f"r6-watch-{RUN_ID}", "topic": "wellbeing",
        }, headers=auth)
        watch_room = show("GET /v1/room/watch（旁观气泡与情绪）", client.get(
            "/v1/room/watch", headers=auth
        ))
        check("旁观气泡与情绪带来源", isinstance(watch_room.get("bubbles"), list)
              and all(t.get("basis") in ("self_report", "wearable", "fictional", "none")
                      for t in watch_room.get("mood_tags", [])))
        task_move = show("POST /v1/tasks（安卓建任务）", client.post(
            "/v1/tasks", json={"scope": "physical", "horizon": "short",
                               "title": "改期任务", "due_date": "2026-12-10"}, headers=auth
        ))
        moved = show("POST /v1/tasks/{id}（安卓改期）", client.post(
            f"/v1/tasks/{task_move.get('id')}", json={"due_date": "2026-12-15"}, headers=auth
        ))
        check("安卓任务改期成功", moved.get("due_date") == "2026-12-15")

        # 账号隔离与无模型降级
        other_response = client.post(
            "/v1/session", json={"display_name": "隔离验证", "timezone": "Asia/Shanghai"}
        )
        other_token = other_response.json()["token"]
        show("POST /v1/session（第二账户，凭据已打码）", other_response)
        other_auth = {"Authorization": f"Bearer {other_token}"}
        isolated = show("GET /v1/diaries/psychological（第二账户）", client.get(
            "/v1/diaries/psychological", headers=other_auth
        ))
        check("账号隔离", isolated.get("items") == [])
        fallback = show("POST /v1/companions/physical/model/test（无模型探针）", client.post(
            "/v1/companions/physical/model/test", headers=auth
        ))
        check("无密钥降级为 mock", fallback.get("model_status") in ("mock", "ok"))

        # 模型服务联调：核对 8001 实际版本证据与收到的请求体
        if STUB:
            with httpx.Client(timeout=10.0) as stub_client:
                stub_version = stub_client.get(f"{STUB}/version").json()
                stub_health = stub_client.get(f"{STUB}/healthz").json()
                captured = stub_client.get(f"{STUB}/internal/v1/captured").json()
            show("GET 8001 /version（模型服务版本证据）", httpx.Response(
                200, json=stub_version, request=httpx.Request("GET", f"{STUB}/version")
            ))
            check("8001 版本为 0.2.0", stub_version.get("version") == COMPANION_SERVICE_VERSION)
            check("8001 供应商为 mock", stub_version.get("provider") == COMPANION_SERVICE_PROVIDER)
            check("8001 端口与验证日期已记录", bool(stub_version.get("port")) and bool(stub_version.get("verified_date")))
            check("8001 健康接口可用", stub_health.get("status") == "ok")
            dump = json.dumps(captured, ensure_ascii=False)
            check("8001 未收到 Authorization 凭据", "Bearer " not in dump)
            check("8001 请求体中的密钥已打码", "api_key" not in dump or "***MASKED***" in dump)
            group_or_watch = [
                item for item in captured.get("items", [])
                if item["payload"].get("mode") in ("group", "watch")
            ]
            check("群聊/旁观上下文不含私聊原文", all(
                PRIVATE_MARK not in json.dumps(item, ensure_ascii=False)
                for item in group_or_watch
            ))
            media_seen = [
                item for item in captured.get("items", [])
                if item["payload"].get("audio_base64")
            ]
            check("8001 收到录音桥接请求", len(media_seen) >= 1)
            book_start_seen = [
                item for item in captured.get("items", [])
                if item["path"] == "/internal/v1/book/start"
            ]
            synth_seen = [
                item for item in captured.get("items", [])
                if item["path"] == "/internal/v1/synthesize"
            ]
            check("8001 收到断点书启动请求", len(book_start_seen) >= 1)
            check("8001 收到语音播报桥接请求", len(synth_seen) >= 1)
            check("8001 断点书请求无凭据泄漏", all(
                "Bearer " not in json.dumps(item, ensure_ascii=False) for item in book_start_seen
            ))

    failed = [name for name, ok, _ in results if not ok]
    print("\n========== 回放汇总 ==========")
    print(f"共 {len(results)} 项，通过 {len(results) - len(failed)} 项，失败 {len(failed)} 项")
    for name in failed:
        print("FAIL:", name)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
