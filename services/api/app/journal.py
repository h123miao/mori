"""Private chat-to-journal flow and the account's calendar categories."""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import clock, companion_client, store
from .auth import current_user, fail
from .contracts import Task as TaskDTO

router = APIRouter(tags=["journal"])
ROLE = Literal["physical", "psychological"]
DEFAULT_CATEGORIES = {
    "study": {"name": "学习", "color": "#73B66A"},
    "health": {"name": "健康", "color": "#63A9D6"},
    "life": {"name": "生活", "color": "#E8AD4C"},
}
FAREWELLS = (
    "拜拜", "拜啦", "再见", "晚安", "我累了", "不想聊天", "不想聊了",
    "先不聊了", "下次再聊", "今天先聊到这", "我先去休息", "我先走了", "bye", "goodbye", "goodnight",
)
FAREWELL_RE = re.compile(
    r"^(?:今天|那个|嗯|好|好了|那|我|有点|真的|太|现在|暂时)*"
    r"(?:" + "|".join(FAREWELLS) + r")(?:呀|啦|了|哈|吧|哦|喽|呢|～|~|先休息.*)?$"
)


def is_farewell(text: str) -> bool:
    clauses = re.split(r"[，。！？、；,.!?;\n]+", unicodedata.normalize("NFKC", text).strip().lower())
    return any(FAREWELL_RE.fullmatch(re.sub(r"\s+", "", part)) for part in clauses)


class Todo(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=160)
    category_id: str = Field(min_length=1, max_length=64)
    done: bool = False


class JournalEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    summary: str = Field(max_length=2000)
    feelings: str = Field(max_length=2000)
    todos: list[Todo] = Field(max_length=30)


class JournalEntry(JournalEdit):
    id: str
    role: ROLE
    day: date
    companion_message: str
    mode_used: Literal["live", "mock", "manual"]


class JournalGenerate(BaseModel):
    role: ROLE
    anchor_id: str = Field(min_length=1, max_length=64)


class CategoryEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=24)
    color: str = Field(pattern=r"^#[A-Fa-f0-9]{6}$")


class Category(CategoryEdit):
    id: str


class CalendarMonth(BaseModel):
    entries: list[JournalEntry]
    categories: list[Category]


def _categories(user_id: str) -> dict[str, dict]:
    categories = {key: {"id": key, **value} for key, value in DEFAULT_CATEGORIES.items()}
    with store.db() as conn:
        rows = conn.execute(
            "SELECT id,name,color FROM journal_categories WHERE user_id=? ORDER BY rowid", (user_id,),
        ).fetchall()
    categories.update({row["id"]: dict(row) for row in rows})
    return categories


def _entry(row) -> dict:
    return {
        **{key: row[key] for key in ("id", "day", "role", "summary", "feelings", "companion_message", "mode_used")},
        "todos": json.loads(row["todos_json"]),
    }


def _save_category(user_id: str, category_id: str, payload: CategoryEdit):
    item = {"id": category_id, "name": payload.name, "color": payload.color.upper()}
    with store.db() as conn:
        conn.execute(
            "INSERT INTO journal_categories(user_id,id,name,color) VALUES(?,?,?,?) "
            "ON CONFLICT(user_id,id) DO UPDATE SET name=excluded.name,color=excluded.color",
            (user_id, category_id, item["name"], item["color"]),
        )
    return item


@router.get("/calendar/{month}", response_model=CalendarMonth)
def calendar(month: str, user=Depends(current_user)):
    try:
        start = date.fromisoformat(month + "-01")
    except ValueError:
        fail(400, "invalid_month", "月份格式为 YYYY-MM")
    user_id = user["user_id"]
    with store.db() as conn:
        rows = conn.execute(
            "SELECT * FROM journal_entries WHERE user_id=? AND day BETWEEN ? AND ? ORDER BY day,rowid",
            (user_id, start.isoformat(), month + "-31"),
        ).fetchall()
    return {"entries": [_entry(row) for row in rows], "categories": list(_categories(user_id).values())}


@router.post("/categories", response_model=Category)
def create_category(payload: CategoryEdit, user=Depends(current_user)):
    return _save_category(user["user_id"], store.new_id("tag"), payload)


@router.put("/categories/{category_id}", response_model=Category)
def update_category(category_id: str, payload: CategoryEdit, user=Depends(current_user)):
    user_id = user["user_id"]
    if category_id not in _categories(user_id):
        fail(404, "category_not_found", "任务分类不存在")
    return _save_category(user_id, category_id, payload)


def _recent_user_messages(user: dict, role: str, anchor_id: str):
    user_id = user["user_id"]
    with store.db() as conn:
        anchor = conn.execute(
            "SELECT rowid,text,created_at FROM messages WHERE user_id=? AND mode=? AND speaker='user' AND id=?",
            (user_id, role, anchor_id),
        ).fetchone()
        if not anchor or not is_farewell(anchor["text"]):
            fail(404, "journal_anchor_not_found", "这条私聊结束消息不存在")
        rows = conn.execute(
            "SELECT text,created_at FROM messages WHERE user_id=? AND mode=? AND speaker='user' "
            "AND rowid<? ORDER BY rowid DESC LIMIT 40", (user_id, role, anchor["rowid"]),
        ).fetchall()
    zone = clock.zone_of(user.get("timezone"))
    day = datetime.fromisoformat(anchor["created_at"].replace("Z", "+00:00")).astimezone(zone).date()
    # “今天跑了三公里，我累了，拜拜”也有值得保留的正文。
    content = [part.strip() for part in re.split(r"[，。！？、；,.!?;\n]+", anchor["text"])
               if part.strip() and not is_farewell(part)]
    notes = ["，".join(content)[:1200]] if content else []
    for row in rows:
        row_day = datetime.fromisoformat(row["created_at"].replace("Z", "+00:00")).astimezone(zone).date()
        if row_day != day or is_farewell(row["text"]):
            break
        if not row["text"].startswith(("[图片：", "[录音：")):
            notes.append(row["text"][:1200])
    return day.isoformat(), notes[::-1]


def _find_generated(conn, user_id: str, payload: JournalGenerate):
    return conn.execute(
        "SELECT * FROM journal_entries WHERE user_id=? AND role=? AND anchor_id=?",
        (user_id, payload.role, payload.anchor_id),
    ).fetchone()


@router.post("/generate", response_model=JournalEntry)
def generate(payload: JournalGenerate, user=Depends(current_user)):
    user_id = user["user_id"]
    with store.db() as conn:
        existing = _find_generated(conn, user_id, payload)
    if existing:
        return _entry(existing)
    day, notes = _recent_user_messages(user, payload.role, payload.anchor_id)
    categories = _categories(user_id)
    config = store.provider_configs(user_id).get(payload.role, {})
    if config.get("provider_id", "mock") != "mock" and not config.get("api_key"):
        fail(409, "journal_key_required", "请先在「我的」重新连接 DeepSeek，再重试生成")
    try:
        if not notes:
            generated = {"summary": "", "feelings": "", "todos": [],
                         "companion_message": "今天先聊到这里，下次见。", "mode_used": "mock"}
        else:
            generated = companion_client.journal({
                "role": payload.role, "notes": notes, "provider_config": config or None,
                "categories": {key: item["name"] for key, item in categories.items()},
            })
        entry = JournalEntry(
            id=store.new_id("jrn"), day=day, role=payload.role,
            summary=generated["summary"], feelings=generated["feelings"],
            todos=[{**item, "id": store.new_id("todo"), "done": False}
                   for item in generated["todos"] if item.get("category_id") in categories],
            companion_message=generated["companion_message"], mode_used=generated["mode_used"],
        ).model_dump(mode="json")
    except (ValueError, ValidationError, TypeError, KeyError, RuntimeError):
        fail(502, "journal_generation_failed", "日记生成失败，请稍后重试")
    with store.db() as conn:
        conn.execute(
            "INSERT INTO journal_entries(id,user_id,day,role,anchor_id,summary,feelings,todos_json,companion_message,mode_used) "
            "VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id,role,anchor_id) DO NOTHING",
            (entry["id"], user_id, day, payload.role, payload.anchor_id, entry["summary"], entry["feelings"],
             json.dumps(entry["todos"], ensure_ascii=False), entry["companion_message"], entry["mode_used"]),
        )
        # 手账正文进入心理报告：保存后必须让该账户的报告缓存失效。
        store.bump_version(user_id, conn)
        return _entry(_find_generated(conn, user_id, payload))


class ManualEntry(JournalEdit):
    role: ROLE = "psychological"
    day: date
    request_id: str = Field(pattern=r"^[a-zA-Z0-9-]{1,64}$")


@router.post("/entries", response_model=JournalEntry)
def create_entry(payload: ManualEntry, user=Depends(current_user)):
    uid = user["user_id"]
    if not (payload.summary or payload.feelings or payload.todos):
        fail(400, "empty_journal", "写下感受、摘要或一项待办再保存吧")
    categories = _categories(uid)
    if any(t.category_id not in categories for t in payload.todos):
        fail(400, "invalid_journal_category", "请使用当前账户已有的任务分类")
    if len({t.id for t in payload.todos}) != len(payload.todos):
        fail(400, "duplicate_journal_todo", "同一手账内的待办编号不能重复")
    with store.db() as conn:
        anchor = "manual-" + payload.request_id
        inserted = conn.execute(
            "INSERT INTO journal_entries(id,user_id,day,role,anchor_id,summary,feelings,todos_json,companion_message,mode_used) "
            "VALUES(?,?,?,?,?,?,?,?, '', 'manual') ON CONFLICT(user_id,role,anchor_id) DO NOTHING",
            (store.new_id("journal"), uid, payload.day.isoformat(), payload.role, anchor, payload.summary, payload.feelings,
             json.dumps([t.model_dump() for t in payload.todos], ensure_ascii=False)))
        if inserted.rowcount:
            store.bump_version(uid, conn)
        return _entry(conn.execute(
            "SELECT * FROM journal_entries WHERE user_id=? AND role=? AND anchor_id=?",
            (uid, payload.role, anchor)).fetchone())


@router.patch("/entries/{entry_id}", response_model=JournalEntry)
def update_entry(entry_id: str, payload: JournalEdit, user=Depends(current_user)):
    user_id = user["user_id"]
    with store.db() as conn:
        exists = conn.execute(
            "SELECT 1 FROM journal_entries WHERE user_id=? AND id=?", (user_id, entry_id),
        ).fetchone()
        if not exists:
            fail(404, "journal_not_found", "日记不存在")
        categories = _categories(user_id)
        if any(todo.category_id not in categories for todo in payload.todos):
            fail(400, "invalid_journal_category", "请使用当前账户已有的任务分类")
        if len({todo.id for todo in payload.todos}) != len(payload.todos):
            fail(400, "duplicate_journal_todo", "同一条待办不能重复保存")
        conn.execute(
            "UPDATE journal_entries SET summary=?,feelings=?,todos_json=? WHERE user_id=? AND id=?",
            (payload.summary, payload.feelings, json.dumps(payload.model_dump()["todos"], ensure_ascii=False),
             user_id, entry_id),
        )
        store.bump_version(user_id, conn)
        row = conn.execute("SELECT * FROM journal_entries WHERE user_id=? AND id=?", (user_id, entry_id)).fetchone()
    return _entry(row)


class PlanFromTodoOut(BaseModel):
    task: TaskDTO
    created: bool


class PlanStatusOut(BaseModel):
    entry_id: str
    todo_id: str
    joined: bool
    task: TaskDTO | None = None


@router.get("/entries/{entry_id}/todos/{todo_id}/plan", response_model=PlanStatusOut)
def plan_status(entry_id: str, todo_id: str, user=Depends(current_user)):
    """查询一条手账待办是否已加入计划——供安卓按钮重启后显示「已加入」状态。"""
    user_id = user["user_id"]
    plan = store.get_todo_plan(user_id, entry_id, todo_id)
    if not plan:
        return {"entry_id": entry_id, "todo_id": todo_id, "joined": False, "task": None}
    with store.db() as conn:
        row = conn.execute(
            "SELECT * FROM tasks WHERE id=? AND user_id=?", (plan["task_id"], user_id)
        ).fetchone()
    task = store._task(row) if row else None
    return {"entry_id": entry_id, "todo_id": todo_id, "joined": bool(task), "task": task}


@router.post("/entries/{entry_id}/todos/{todo_id}/plan", response_model=PlanFromTodoOut)
def plan_from_todo(entry_id: str, todo_id: str, user=Depends(current_user)):
    """把一条已保存手账待办转成短期计划任务。

    - 归属：只允许把手账属于本账户的待办加入计划（越权 404）。
    - 幂等：同一 (账户, 手账, 待办) 只创建一条任务；重复调用返回原任务，created=false。
    - 完成：任务状态只经 /v1/tasks/{id}/confirm 由本人确认；穿戴/心率/情绪读数不会改任务状态。
    """
    user_id = user["user_id"]
    with store.db() as conn:
        row = conn.execute(
            "SELECT * FROM journal_entries WHERE user_id=? AND id=?", (user_id, entry_id)
        ).fetchone()
    if not row:
        fail(404, "journal_not_found", "手账不存在")
    todos = json.loads(row["todos_json"])
    todo = next((t for t in todos if t.get("id") == todo_id), None)
    if not todo:
        fail(404, "journal_todo_not_found", "待办不存在")
    # 手账的角色就是任务范围；截止日取手账当天，归入当期报告窗口。
    task, created = store.create_plan_from_todo(
        user_id, entry_id, todo_id, row["role"], todo["title"], row["day"]
    )
    return {"task": task, "created": created}
