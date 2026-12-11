#!/usr/bin/env python3
"""
MORI 业务服务 8000 的最小桩实现，仅用于安卓端真实模式联调自测。
覆盖：health / session / account / onboarding / chat / reports / tasks /
      memories / wearables / voice transcribe / topics / companions / milestones / diaries
不连数据库、不调模型；所有回复带 source 标记，便于端上验证「来源可追溯」。
"""
import json
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

TOKEN = "tok-live-001"
USER_ID = "u-live-001"
LATENCY = 0.12  # 制造真实网络延迟，让加载态可见

CHATS = {}


def report(period, scope, anchor):
    sections = []
    if scope == "physical":
        sections = [
            {"id": "metrics", "title": "基础生理状况", "rows": [
                {"label": "睡眠时长", "value": "7 小时 05 分", "source": "wearable"},
                {"label": "运动记录", "value": "步行 26 分", "source": "wearable"},
                {"label": "静息心率", "value": "67 次/分", "source": "wearable"},
                {"label": "血氧", "value": None, "source": "wearable"},
            ]},
            {"id": "analysis", "title": "健康分析", "rows": [
                {"label": "今天有步行记录，晚上久坐时间偏长。", "value": None,
                 "source": "wearable + chat_summary"},
            ]},
        ]
    else:
        sections = [
            {"id": "wearable_mood", "title": "手表状态", "rows": [
                {"label": "压力指数", "value": "41", "source": "wearable"},
                {"label": "元气值", "value": "70", "source": "wearable"},
            ]},
            {"id": "day_log", "title": "今天发生的事", "rows": [
                {"label": "完成小组讨论", "value": None, "source": "self_report"},
            ]},
        ]
    return {
        "period": period, "scope": scope,
        "start_date": anchor, "end_date": anchor,
        "sections": sections,
        "tasks": [
            {"id": "t-walk-01", "scope": "physical", "horizon": "short",
             "title": "晚饭后散步 20 分钟", "due_date": anchor, "status": "pending",
             "reminder_frequency": "once"}
        ],
        "previous_tasks": [
            {"id": "t-prev-1", "scope": scope, "horizon": "short", "title": "昨日完成：整理笔记",
             "due_date": anchor, "status": "completed", "confirmed_on": anchor,
             "event_id": "evt-prev-1"}
        ],
        "has_demo_data": False,
    }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        print("[stub] %s %s" % (self.command, self.path), flush=True)

    def _send(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authed(self):
        return self.headers.get("Authorization") == f"Bearer {TOKEN}"

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            return json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            return {}

    def do_GET(self):
        time.sleep(LATENCY)
        parsed = urlparse(self.path)
        path = parsed.path
        q = parse_qs(parsed.query)

        if path == "/health":
            return self._send(200, {"status": "ok", "service": "mori-stub"})
        if path in ("/v1/account", "/v1/v1/account") and not self._authed():
            return self._send(401, {"error": {"message": "unauthorized"}})
        if path == "/v1/account":
            return self._send(200, {"user_id": USER_ID, "display_name": "小 mori",
                                    "timezone": "Asia/Shanghai", "onboarding_complete": True})
        if path.startswith("/v1/chat/"):
            mode = path.rsplit("/", 1)[-1]
            return self._send(200, {"items": CHATS.get(mode, [
                {"id": f"{mode}-1", "speaker": "user", "text": "今天有点累",
                 "created_at": "2026-12-11 20:10", "mood": "neutral"},
                {"id": f"{mode}-2",
                 "speaker": "psychological" if mode == "psychological" else "physical",
                 "text": "先歇一会儿，睡前可以读两页书。",
                 "created_at": "2026-12-11 20:11", "mood": "happy"},
            ])})
        if path.startswith("/v1/reports/"):
            period = path.rsplit("/", 1)[-1]
            scope = (q.get("scope") or ["physical"])[0]
            anchor = (q.get("anchor") or ["2026-12-11"])[0]
            return self._send(200, report(period, scope, anchor))
        if path == "/v1/tasks":
            return self._send(200, {"items": [
                {"id": "t-walk-01", "scope": "physical", "horizon": "short",
                 "title": "晚饭后散步 20 分钟", "due_date": "2026-12-11", "status": "pending"},
                {"id": "t-exam-01", "scope": "psychological", "horizon": "short",
                 "title": "复习高数第三章", "due_date": "2026-12-12", "status": "pending",
                 "reminder_frequency": "exam_countdown"},
            ]})
        if path == "/v1/memories":
            return self._send(200, {"items": [
                {"id": "m-1", "content": "在读书会认识了一位新朋友", "source": "chat_summary",
                 "created_at": "2026-12-04", "shared": False},
                {"id": "m-2", "content": "最近在准备高数考试", "source": "self_report",
                 "created_at": "2026-12-06", "shared": False},
            ]})
        if path == "/v1/wearables/state":
            return self._send(200, {"api_available": True, "permission_state": "not_requested",
                                    "source": "manual", "source_name": "手工记录",
                                    "last_sync_at": "2026-12-11", "steps": "26 分钟步行",
                                    "note": "服务端返回；真机由 Health Connect 授权后读取"})
        if path == "/v1/topics":
            return self._send(200, {"items": [
                {"id": "tp-1", "title": "把注意力放回当下", "summary": "正念入门",
                 "source": "public", "source_name": "心理健康科普",
                 "url": "https://example.org/mindfulness", "published_at": "2026-12-09", "demo": False},
            ]})
        if path == "/v1/companions":
            return self._send(200, {"items": [
                {"role": "physical", "name": "阿衡", "age": 21, "chapters": [
                    {"age": 12, "title": "初见", "summary": "好奇心的开始"}],
                 "model_status": "ready", "book_status": "generating", "book_progress": 42,
                 "book_updated_at": "2026-12-11", "max_age": 30},
                {"role": "psychological", "name": "小栖", "age": 20, "chapters": [],
                 "model_status": "ready", "book_status": "empty", "book_progress": 0, "max_age": 30},
            ]})
        if path == "/v1/milestones":
            return self._send(200, {"items": [
                {"icon": "calendar", "title": "人生大事", "detail": "完成考研初试",
                 "archive_tag": "milestone"},
            ]})
        if path.startswith("/v1/diaries/"):
            kind = path.rsplit("/", 1)[-1]
            return self._send(200, {"items": [
                {"id": f"d-{kind}-1", "kind": kind, "origin": "ai", "title": "第一章 · 认识自己",
                 "body": "服务端生成的草稿。", "day": "2026-12-11", "status": "draft", "readonly": True},
            ]})
        return self._send(404, {"error": {"message": f"no route {path}"}})

    def do_POST(self):
        time.sleep(LATENCY)
        path = urlparse(self.path).path
        body = self._body()

        if path == "/v1/session":
            return self._send(200, {"user_id": USER_ID,
                                    "display_name": body.get("display_name", "小 mori"),
                                    "timezone": "Asia/Shanghai", "token": TOKEN,
                                    "onboarding_complete": False})
        if not self._authed():
            return self._send(401, {"error": {"message": "unauthorized"}})
        if path == "/v1/onboarding":
            return self._send(200, {"user_id": USER_ID, "display_name": "小 mori",
                                    "timezone": "Asia/Shanghai", "onboarding_complete": True})
        if path.endswith("/turn") and path.startswith("/v1/chat/"):
            mode = path.split("/")[3]
            text = body.get("text") or "（语音）"
            msgs = CHATS.setdefault(mode, [])
            msgs.append({"id": f"{mode}-u{len(msgs)}", "speaker": "user", "text": text,
                         "created_at": "2026-12-11 20:20", "mood": "neutral"})
            msgs.append({"id": f"{mode}-a{len(msgs)}",
                         "speaker": "psychological" if mode == "psychological" else "physical",
                         "text": "收到，我记下了。", "created_at": "2026-12-11 20:20", "mood": "happy"})
            return self._send(200, {"messages": msgs[-2:]})
        if path.endswith("/confirm") and path.startswith("/v1/tasks/"):
            tid = path.split("/")[3]
            return self._send(200, {"id": tid, "scope": "physical", "horizon": "short",
                                    "title": "晚饭后散步 20 分钟",
                                    "due_date": body.get("confirmed_on"),
                                    "status": body.get("status", "completed"),
                                    "confirmed_on": body.get("confirmed_on"),
                                    "event_id": body.get("event_id")})
        if path == "/v1/memories":
            return self._send(200, {"items": [
                {"id": "m-3", "content": body.get("content", ""),
                 "source": body.get("source", "self_report"), "created_at": "2026-12-11"},
            ]})
        if re.match(r"^/v1/memories/[^/]+/restore$", path):
            return self._send(200, {"items": []})
        if path == "/v1/wearables/permission":
            state = body.get("state", "not_requested")
            return self._send(200, {"api_available": True, "permission_state": state,
                                    "source": "band" if state == "granted" else "manual",
                                    "source_name": "手环（服务端）" if state == "granted" else "手工记录",
                                    "last_sync_at": "2026-12-11", "steps": "26 分钟步行",
                                    "note": "服务端已记录授权状态"})
        if path.startswith("/v1/companions/") and path.endswith("/book"):
            role = path.split("/")[3]
            return self._send(200, {"role": role, "name": "阿衡" if role == "physical" else "小栖",
                                    "age": 21, "chapters": [
                                        {"age": 12, "title": "初见", "summary": "好奇心的开始"},
                                        {"age": 20, "title": "同行", "summary": "找到自己的位置"}],
                                    "model_status": "ready", "book_status": "ready",
                                    "book_progress": 100, "book_updated_at": "2026-12-11",
                                    "max_age": body.get("max_age", 30)})
        if path == "/v1/voice/transcribe":
            return self._send(200, {"text": "我想聊聊今天的小组讨论"})
        return self._send(404, {"error": {"message": f"no route {path}"}})

    def do_DELETE(self):
        time.sleep(LATENCY)
        if not self._authed():
            return self._send(401, {"error": {"message": "unauthorized"}})
        return self._send(200, {"items": []})


if __name__ == "__main__":
    print("[stub] listening on 0.0.0.0:8000", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
