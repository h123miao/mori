"""SQLite 持久化层。

所有查询都以 user_id（由 Bearer token 解析得到）为边界；客户端传来的 user_id
永远不会进入这里的函数参数。密钥只存进程内存，不写数据库。
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterator
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import clock

API_ROOT = Path(__file__).resolve().parent.parent

SCHEMA = """
CREATE TABLE IF NOT EXISTS journal_categories (
    user_id TEXT NOT NULL,
    id TEXT NOT NULL,
    name TEXT NOT NULL,
    color TEXT NOT NULL,
    PRIMARY KEY (user_id, id)
);

CREATE TABLE IF NOT EXISTS journal_entries (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    day TEXT NOT NULL,
    role TEXT NOT NULL,
    anchor_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    feelings TEXT NOT NULL,
    todos_json TEXT NOT NULL,
    companion_message TEXT NOT NULL,
    mode_used TEXT NOT NULL,
    UNIQUE (user_id, role, anchor_id)
);
CREATE INDEX IF NOT EXISTS idx_journal_user_day ON journal_entries(user_id, day);

-- 手账待办转计划：同一条待办（user+entry+todo）只允许创建一条任务，重试返回原任务。
CREATE TABLE IF NOT EXISTS todo_plans (
    user_id TEXT NOT NULL,
    entry_id TEXT NOT NULL,
    todo_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, entry_id, todo_id)
);

CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    token TEXT UNIQUE NOT NULL,
    display_name TEXT NOT NULL,
    timezone TEXT NOT NULL,
    onboarding_complete INTEGER NOT NULL DEFAULT 0,
    data_version INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS health_profiles (
    user_id TEXT PRIMARY KEY,
    favorite_sports TEXT NOT NULL DEFAULT '[]',
    height_cm REAL,
    weight_kg REAL,
    sleep_note TEXT,
    activity_note TEXT
);

CREATE TABLE IF NOT EXISTS onboarding_profiles (
    user_id TEXT PRIMARY KEY,
    mood TEXT,
    interests TEXT NOT NULL DEFAULT '[]',
    research_topics TEXT NOT NULL DEFAULT '[]',
    concerns TEXT NOT NULL DEFAULT '[]',
    emotional_pressure TEXT,
    financial_pressure TEXT,
    draft_diary_id TEXT
);

CREATE TABLE IF NOT EXISTS companions (
    user_id TEXT NOT NULL,
    role TEXT NOT NULL,
    name TEXT NOT NULL,
    age INTEGER NOT NULL,
    keywords TEXT NOT NULL DEFAULT '[]',
    book_status TEXT NOT NULL DEFAULT 'empty',
    provider_id TEXT NOT NULL DEFAULT 'mock',
    model_name TEXT NOT NULL DEFAULT '',
    model_status TEXT NOT NULL DEFAULT 'mock',
    born_on TEXT,
    animal_id TEXT,
    animal_emoji TEXT,
    animal_en TEXT,
    animal_species TEXT,
    animal_personality TEXT,
    island_region TEXT,
    island_region_key TEXT,
    island_region_function TEXT,
    animal_json TEXT,
    PRIMARY KEY (user_id, role)
);

CREATE TABLE IF NOT EXISTS companion_books (
    user_id TEXT NOT NULL,
    role TEXT NOT NULL,
    chapters TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'ready',
    model_version TEXT,
    provider TEXT,
    verified_date TEXT,
    created_at TEXT,
    PRIMARY KEY (user_id, role)
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    speaker TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    mood TEXT NOT NULL DEFAULT 'neutral',
    topic_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_messages_user_mode ON messages(user_id, mode);

CREATE TABLE IF NOT EXISTS request_log (
    user_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, request_id)
);

CREATE TABLE IF NOT EXISTS meal_log (
    user_id TEXT NOT NULL, id TEXT NOT NULL, day TEXT NOT NULL, body TEXT NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(user_id,id)
);
CREATE TABLE IF NOT EXISTS diaries (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    origin TEXT NOT NULL,
    role TEXT,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    day TEXT NOT NULL,
    status TEXT NOT NULL,
    readonly INTEGER NOT NULL,
    use_in_chat INTEGER NOT NULL DEFAULT 0,
    archive_tag TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_diaries_user_kind_day ON diaries(user_id, kind, day);

-- 搭子从生成那天开始长大：每天一条虚构人生日记，按 user+role+day 幂等。
CREATE TABLE IF NOT EXISTS life_diaries (
    user_id TEXT NOT NULL,
    role TEXT NOT NULL,
    day TEXT NOT NULL,
    born_on TEXT NOT NULL,
    day_index INTEGER NOT NULL,
    life_day INTEGER NOT NULL,
    display_age INTEGER NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    text TEXT NOT NULL,
    source TEXT NOT NULL,
    summary_source TEXT NOT NULL,
    mode_used TEXT NOT NULL,
    model_version TEXT,
    diary_id TEXT,
    message_id TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, role, day)
);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    scope TEXT NOT NULL,
    horizon TEXT NOT NULL,
    title TEXT NOT NULL,
    due_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    confirmed_on TEXT,
    parent_id TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_user_scope ON tasks(user_id, scope);

CREATE TABLE IF NOT EXISTS task_events (
    event_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    status TEXT NOT NULL,
    confirmed_on TEXT NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wearable_records (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    day TEXT NOT NULL,
    metric_key TEXT NOT NULL,
    value TEXT,
    unit TEXT,
    source TEXT NOT NULL,
    source_name TEXT NOT NULL,
    external_id TEXT,
    dedupe_key TEXT NOT NULL,
    collected_at TEXT,
    timezone TEXT,
    authorization_scope TEXT,
    data_type TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (user_id, dedupe_key)
);
CREATE INDEX IF NOT EXISTS idx_wearables_user_day ON wearable_records(user_id, day);

-- 第 12 轮：运动健康绑定/授权状态。一个用户一条；撤销与解绑均留审计。
CREATE TABLE IF NOT EXISTS health_connections (
    user_id TEXT PRIMARY KEY,
    provider TEXT NOT NULL DEFAULT 'none',
    status TEXT NOT NULL DEFAULT 'unbound',        -- unbound | connected | revoked
    authorized_scopes_json TEXT NOT NULL DEFAULT '[]',
    physical_access INTEGER NOT NULL DEFAULT 1,
    psychological_access INTEGER NOT NULL DEFAULT 1,
    source_name TEXT,
    external_account TEXT,
    last_sync_at TEXT,
    last_sync_status TEXT,
    revoked_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 第 12 轮：每次同步/删除的溯源运行记录。
CREATE TABLE IF NOT EXISTS health_sync_runs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    status TEXT NOT NULL,
    accepted INTEGER NOT NULL DEFAULT 0,
    updated INTEGER NOT NULL DEFAULT 0,
    unchanged INTEGER NOT NULL DEFAULT 0,
    mode TEXT NOT NULL DEFAULT 'incremental',
    window_start TEXT,
    window_end TEXT,
    note TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sync_runs_user ON health_sync_runs(user_id, created_at);

CREATE TABLE IF NOT EXISTS topics (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    source TEXT NOT NULL,
    source_name TEXT NOT NULL,
    url TEXT,
    published_at TEXT,
    reason TEXT,
    external_id TEXT,
    fetched_at TEXT,
    demo INTEGER NOT NULL DEFAULT 0,
    user_id TEXT
);

CREATE TABLE IF NOT EXISTS room (
    user_id TEXT PRIMARY KEY,
    physical_outfit TEXT NOT NULL DEFAULT '',
    psychological_outfit TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS watch_state (
    user_id TEXT PRIMARY KEY,
    paused INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS topic_settings (
    user_id TEXT PRIMARY KEY,
    external_requests_enabled INTEGER NOT NULL DEFAULT 1,
    reason TEXT
);

CREATE TABLE IF NOT EXISTS report_cache (
    user_id TEXT NOT NULL,
    period TEXT NOT NULL,
    scope TEXT NOT NULL,
    anchor TEXT NOT NULL,
    data_version INTEGER NOT NULL,
    payload TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, period, scope, anchor)
);

-- 与私聊分开的摘要：只有用户主动创建并授权的摘要才可跨场景共享。
CREATE TABLE IF NOT EXISTS shared_summaries (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    scope TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

-- 每条授权都是可操作对象：授予 / 拒绝 / 撤销，撤销即清理检索缓存。
CREATE TABLE IF NOT EXISTS authorizations (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    scope TEXT NOT NULL,
    audience TEXT NOT NULL,
    summary_id TEXT,
    status TEXT NOT NULL,
    note TEXT,
    granted_at TEXT NOT NULL,
    revoked_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_auth_user_scope ON authorizations(user_id, scope, status);

-- 检索缓存：授权撤回/摘要停用/记忆删除时按用户与范围失效。
CREATE TABLE IF NOT EXISTS retrieval_cache (
    user_id TEXT NOT NULL,
    cache_key TEXT NOT NULL,
    payload TEXT NOT NULL,
    scope TEXT,
    authorization_id TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, cache_key)
);

-- 一次性提醒：由任务时点触发，需要用户明确同意，完成仍走确认端点。
CREATE TABLE IF NOT EXISTS reminders (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    title TEXT NOT NULL,
    trigger_at TEXT NOT NULL,
    timezone TEXT NOT NULL,
    consent INTEGER NOT NULL DEFAULT 0,
    frequency TEXT NOT NULL DEFAULT 'once',
    status TEXT NOT NULL DEFAULT 'scheduled',
    revision INTEGER NOT NULL DEFAULT 0,
    note TEXT,
    created_at TEXT NOT NULL,
    closed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders(user_id, status, trigger_at);

CREATE TABLE IF NOT EXISTS reminder_events (
    event_key TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    reminder_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    detail TEXT,
    occurred_at TEXT NOT NULL
);

-- 用户记忆删除后的 30 天回收站；期满由可控时钟清理。
CREATE TABLE IF NOT EXISTS memory_recycle (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    ref_id TEXT NOT NULL,
    label TEXT NOT NULL,
    payload TEXT NOT NULL,
    deleted_at TEXT NOT NULL,
    purge_after TEXT NOT NULL
);

-- 话题反馈：不感兴趣后不再出现在候选里。
CREATE TABLE IF NOT EXISTS topic_feedback (
    user_id TEXT NOT NULL,
    topic_id TEXT NOT NULL,
    feedback TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, topic_id)
);

-- 第六轮：断点人生书任务。归属严格绑定 user_id+role；只存逐龄摘要，不存长篇正文。
CREATE TABLE IF NOT EXISTS lifecycle_books (
    user_id TEXT NOT NULL,
    role TEXT NOT NULL,
    book_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    next_age INTEGER NOT NULL DEFAULT 1,
    total_chars INTEGER NOT NULL DEFAULT 0,
    target_chars INTEGER NOT NULL DEFAULT 60000,
    max_age INTEGER NOT NULL DEFAULT 18,
    chapters_summary TEXT NOT NULL DEFAULT '[]',
    owner_user_id TEXT,
    model_version TEXT,
    provider TEXT,
    verified_date TEXT,
    request_fingerprint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, role)
);

-- 第六轮：语音转写草稿，用户确认后才进入聊天。
CREATE TABLE IF NOT EXISTS voice_transcripts (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    role TEXT NOT NULL,
    text TEXT NOT NULL,
    mode_used TEXT NOT NULL DEFAULT 'mock',
    draft INTEGER NOT NULL DEFAULT 1,
    confirmed INTEGER NOT NULL DEFAULT 0,
    confirmed_mode TEXT,
    created_at TEXT NOT NULL,
    confirmed_at TEXT,
    edited_text TEXT
);
"""

DEMO_TOPICS = [
    (
        "topic_demo_wellbeing",
        "把睡眠当成一段对话",
        "演示用话题：记录睡前一小时的身体感受，不引用任何外部文章。",
        "demo",
        "MORI 演示内容",
        None,
        "2026-12-01",
        1,
    ),
    (
        "topic_demo_news",
        "【示例新闻】今天的一条好消息",
        "示例新闻话题：内容由 MORI 构造，不代表任何真实媒体报道。",
        "news",
        "MORI 示例新闻",
        None,
        "2026-12-01",
        1,
    ),
    (
        "topic_demo_fiction",
        "如果搭子会写小说",
        "演示用话题：虚构角色故事，只出现在角色故事与 AI 日记中。",
        "demo",
        "MORI 演示内容",
        None,
        "2026-12-01",
        1,
    ),
    (
        "topic_demo_github",
        "【示例 GitHub】开源健康记录项目",
        "GitHub 话题候选示例：保留原链接；示例条目不代表已核验的推荐。",
        "github",
        "GitHub（示例候选）",
        "https://github.com/topics/health",
        "2026-12-01",
        1,
    ),
]

# 进程内密钥：重启即丢失，符合“首轮只放内存、重启提示重填”。
_MEMORY_SECRETS: dict[tuple[str, str], str] = {}
_MEMORY_LOCK = threading.Lock()


def db_path() -> Path:
    raw = os.getenv("MORI_DB_PATH", "data/mori.sqlite3")
    path = Path(raw)
    return path if path.is_absolute() else API_ROOT / path


from contextvars import ContextVar

_island_tx = ContextVar("island_tx", default=None)


@contextmanager
def island_transaction():
    """Commit one local island day and its projections together, never across an await."""
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        token = _island_tx.set(conn)
        try:
            yield conn
        finally:
            _island_tx.reset(token)


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    active = _island_tx.get()
    if active is not None:
        yield active
        return
    conn = sqlite3.connect(str(db_path()), timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:20]}"


def now_iso() -> str:
    return clock.now_iso()


def zone(user: dict[str, Any]) -> ZoneInfo:
    return clock.zone_of(user.get("timezone"))


def user_now(user: dict[str, Any]) -> datetime:
    return clock.local_now(user.get("timezone"))


def user_today(user: dict[str, Any]) -> date:
    return user_now(user).date()


def wearable_window(user: dict[str, Any]) -> tuple[date, date]:
    try:
        days = int(os.getenv("MORI_WEARABLE_WINDOW_DAYS", "366"))
    except ValueError:
        days = 366
    today = user_today(user)
    return today - timedelta(days=max(1, days)), today + timedelta(days=1)


def parse_day(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("日期必须是 YYYY-MM-DD") from exc


def init_db() -> None:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with db() as conn:
        conn.executescript(SCHEMA)
        # 兼容已存在的演示库：缺列时补齐，不改既有数据。
        existing = {
            row["name"] for row in conn.execute("PRAGMA table_info(onboarding_profiles)")
        }
        for column, ddl in (
            ("emotional_pressure", "TEXT"),
            ("financial_pressure", "TEXT"),
        ):
            if column not in existing:
                conn.execute(f"ALTER TABLE onboarding_profiles ADD COLUMN {column} {ddl}")
        diary_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(diaries)")
        }
        if "is_example" not in diary_columns:
            conn.execute("ALTER TABLE diaries ADD COLUMN is_example INTEGER NOT NULL DEFAULT 0")
        companion_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(companions)")
        }
        if "born_on" not in companion_columns:
            conn.execute("ALTER TABLE companions ADD COLUMN born_on TEXT")
        for column, ddl in (
            ("animal_id", "TEXT"),
            ("animal_emoji", "TEXT"),
            ("animal_en", "TEXT"),
            ("animal_species", "TEXT"),
            ("animal_personality", "TEXT"),
            ("island_region", "TEXT"),
            ("island_region_key", "TEXT"),
            ("island_region_function", "TEXT"),
            ("animal_json", "TEXT"),
        ):
            if column not in companion_columns:
                conn.execute(f"ALTER TABLE companions ADD COLUMN {column} {ddl}")
        book_columns = {row["name"] for row in conn.execute("PRAGMA table_info(companion_books)")}
        for column, ddl in (
            ("status", "TEXT NOT NULL DEFAULT 'ready'"),
            ("model_version", "TEXT"),
            ("provider", "TEXT"),
            ("verified_date", "TEXT"),
            ("created_at", "TEXT"),
        ):
            if column not in book_columns:
                conn.execute(f"ALTER TABLE companion_books ADD COLUMN {column} {ddl}")
        # 第六轮迁移：topics 增加主题与来源故障状态；旧库缺列时补齐。
        topic_columns = {row["name"] for row in conn.execute("PRAGMA table_info(topics)")}
        if "topic" not in topic_columns:
            conn.execute("ALTER TABLE topics ADD COLUMN topic TEXT")
        if "source_status" not in topic_columns:
            conn.execute("ALTER TABLE topics ADD COLUMN source_status TEXT NOT NULL DEFAULT 'ok'")
        # 第 08 轮迁移：穿戴记录补齐来源溯源字段；话题补齐推荐理由/外部来源去重字段。
        wearable_columns = {row["name"] for row in conn.execute("PRAGMA table_info(wearable_records)")}
        for column, ddl in (
            ("collected_at", "TEXT"),
            ("timezone", "TEXT"),
            ("authorization_scope", "TEXT"),
            ("data_type", "TEXT"),
        ):
            if column not in wearable_columns:
                conn.execute(f"ALTER TABLE wearable_records ADD COLUMN {column} {ddl}")
        # 第 12 轮：data_kind 区分 observed(真实读数)/missing(设备未返回)/demo；
        # 缺失与数值 0 严格区分，统计时排除 missing 但覆盖天数可计入。
        if "data_kind" not in wearable_columns:
            conn.execute("ALTER TABLE wearable_records ADD COLUMN data_kind TEXT")
        for column, ddl in (
            ("reason", "TEXT"),
            ("external_id", "TEXT"),
            ("fetched_at", "TEXT"),
        ):
            if column not in topic_columns:
                conn.execute(f"ALTER TABLE topics ADD COLUMN {column} {ddl}")
        # 第九轮迁移：语音转写草稿保存用户修订稿，确认时只落库一次。
        voice_columns = {row["name"] for row in conn.execute("PRAGMA table_info(voice_transcripts)")}
        if "edited_text" not in voice_columns:
            conn.execute("ALTER TABLE voice_transcripts ADD COLUMN edited_text TEXT")
        for row in DEMO_TOPICS:
            conn.execute(
                "INSERT OR IGNORE INTO topics "
                "(id,title,summary,source,source_name,url,published_at,demo,user_id) "
                "VALUES (?,?,?,?,?,?,?,?,NULL)",
                row,
            )


def bump_version(user_id: str, conn: sqlite3.Connection | None = None) -> None:
    if conn is not None:
        conn.execute("UPDATE users SET data_version = data_version + 1 WHERE user_id = ?", (user_id,))
        return
    with db() as own:
        own.execute("UPDATE users SET data_version = data_version + 1 WHERE user_id = ?", (user_id,))


# ---------- 账户 ----------

def create_user(display_name: str, timezone_name: str) -> dict[str, Any]:
    user_id = new_id("usr")
    token = uuid.uuid4().hex + uuid.uuid4().hex[:8]
    created = now_iso()
    with db() as conn:
        conn.execute(
            "INSERT INTO users (user_id,token,display_name,timezone,onboarding_complete,created_at) "
            "VALUES (?,?,?,?,0,?)",
            (user_id, token, display_name, timezone_name, created),
        )
        born_on = clock.local_date(timezone_name).isoformat()
        for role in ("physical", "psychological"):
            name = "阿衡" if role == "physical" else "小栖"
            conn.execute(
                "INSERT INTO companions (user_id,role,name,age,keywords,born_on) "
                "VALUES (?,?,?,?, '[]', ?)",
                (user_id, role, name, 24 if role == "physical" else 25, born_on),
            )
        conn.execute(
            "INSERT INTO room (user_id,physical_outfit,psychological_outfit) VALUES (?,?,?)",
            (user_id, "", ""),
        )
        conn.execute("INSERT INTO watch_state (user_id,paused) VALUES (?,0)", (user_id,))
    return get_user_by_id(user_id)  # type: ignore[return-value]


def get_user_by_token(token: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE token = ?", (token,)).fetchone()
    return dict(row) if row else None


def get_user_by_id(user_id: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def set_onboarding_complete(user_id: str) -> None:
    with db() as conn:
        conn.execute("UPDATE users SET onboarding_complete = 1 WHERE user_id = ?", (user_id,))
        bump_version(user_id, conn)


# ---------- 首次问答 / 档案 ----------

def save_onboarding(
    user_id: str,
    mood: str | None,
    interests: list[str],
    research_topics: list[str],
    concerns: list[str],
    health_profile: dict[str, Any],
    draft_diary_id: str | None,
    emotional_pressure: str | None = None,
    financial_pressure: str | None = None,
) -> None:
    with db() as conn:
        conn.execute(
            "INSERT INTO onboarding_profiles "
            "(user_id,mood,interests,research_topics,concerns,emotional_pressure,financial_pressure,draft_diary_id) "
            "VALUES (?,?,?,?,?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET mood=excluded.mood, interests=excluded.interests, "
            "research_topics=excluded.research_topics, concerns=excluded.concerns, "
            "emotional_pressure=excluded.emotional_pressure, financial_pressure=excluded.financial_pressure, "
            "draft_diary_id=COALESCE(excluded.draft_diary_id, onboarding_profiles.draft_diary_id)",
            (
                user_id,
                mood,
                json.dumps(interests, ensure_ascii=False),
                json.dumps(research_topics, ensure_ascii=False),
                json.dumps(concerns, ensure_ascii=False),
                emotional_pressure,
                financial_pressure,
                draft_diary_id,
            ),
        )
        # 生理档案独立表：心理第一章不会写入这里，生理指标也不会进入日记表。
        conn.execute(
            "INSERT INTO health_profiles "
            "(user_id,favorite_sports,height_cm,weight_kg,sleep_note,activity_note) "
            "VALUES (?,?,?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET favorite_sports=excluded.favorite_sports, "
            "height_cm=excluded.height_cm, weight_kg=excluded.weight_kg, "
            "sleep_note=excluded.sleep_note, activity_note=excluded.activity_note",
            (
                user_id,
                json.dumps(health_profile.get("favorite_sports", []), ensure_ascii=False),
                health_profile.get("height_cm"),
                health_profile.get("weight_kg"),
                health_profile.get("sleep_note"),
                health_profile.get("activity_note"),
            ),
        )
        bump_version(user_id, conn)


def get_onboarding(user_id: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute("SELECT * FROM onboarding_profiles WHERE user_id = ?", (user_id,)).fetchone()
        health = conn.execute("SELECT * FROM health_profiles WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        return None
    result = dict(row)
    for key in ("interests", "research_topics", "concerns"):
        result[key] = json.loads(result.get(key) or "[]")
    result["health_profile"] = dict(health) if health else None
    if result["health_profile"]:
        result["health_profile"]["favorite_sports"] = json.loads(
            result["health_profile"].get("favorite_sports") or "[]"
        )
    return result


# ---------- 搭子 ----------

def list_companions(user_id: str) -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM companions WHERE user_id = ? ORDER BY role", (user_id,)
        ).fetchall()
    return [_companion(dict(r)) for r in rows]


def get_companion(user_id: str, role: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM companions WHERE user_id = ? AND role = ?", (user_id, role)
        ).fetchone()
    return _companion(dict(row)) if row else None


def _companion(row: dict[str, Any]) -> dict[str, Any]:
    row["keywords"] = json.loads(row.get("keywords") or "[]")
    row["can_edit"] = True
    if not row.get("model_name") and default_deepseek_config():
        row["provider_id"] = "deepseek"
        if row.get("model_status") == "mock":
            row["model_status"] = "not_tested"
    row.pop("model_name", None)
    # 完整角色基础素材（含自定义角色的世界观/职业/道具/外形）以 JSON 落地，
    # 读取时展开为扁平字段，供契约与安卓端显示；缺列/缺值时保持旧行为。
    raw_json = row.get("animal_json")
    if raw_json:
        try:
            animal = json.loads(raw_json)
            if isinstance(animal, dict):
                row["animal_custom"] = bool(animal.get("custom"))
                row["custom"] = bool(animal.get("custom"))
                for key in ("color", "identity", "traits", "props", "appearance"):
                    if animal.get(key):
                        row[f"animal_{key}"] = animal[key]
        except (ValueError, TypeError):
            pass
    return row


def companion_animal(companion: dict[str, Any]) -> dict[str, Any] | None:
    """从搭子记录还原完整角色字典（含自定义角色的世界观/职业/道具/外形）。"""
    raw = companion.get("animal_json")
    if not raw:
        return None
    try:
        animal = json.loads(raw)
        return animal if isinstance(animal, dict) else None
    except (ValueError, TypeError):
        return None


def update_companion(user_id: str, role: str, name: str, age: int, keywords: list[str]) -> dict[str, Any] | None:
    with db() as conn:
        conn.execute(
            "UPDATE companions SET name=?, age=?, keywords=? WHERE user_id=? AND role=?",
            (name, age, json.dumps(keywords, ensure_ascii=False), user_id, role),
        )
    return get_companion(user_id, role)


def select_animals(
    user_id: str,
    physical: dict[str, Any],
    psychological: dict[str, Any],
    day: str,
) -> dict[str, Any]:
    """Bind two chosen animals to the two companions and restart their growth day."""
    with db() as conn:
        for role, animal in (("physical", physical), ("psychological", psychological)):
            previous = conn.execute(
                "SELECT animal_id FROM companions WHERE user_id=? AND role=?", (user_id, role),
            ).fetchone()
            if previous and previous[0] == animal["id"]:
                # Saving an unchanged companion must not restart its growth or erase diary links.
                if animal.get("custom"):
                    conn.execute(
                        "UPDATE companions SET animal_json=?,animal_personality=?,island_region=?,"
                        "island_region_key=?,island_region_function=? WHERE user_id=? AND role=?",
                        (json.dumps(animal, ensure_ascii=False), animal["personality"], animal["region"],
                         animal["region_key"], animal["region_function"], user_id, role),
                    )
                continue
            conn.execute(
                "UPDATE companions SET name=?, age=1, keywords='[]', born_on=?, "
                "animal_id=?, animal_emoji=?, animal_en=?, animal_species=?, "
                "animal_personality=?, island_region=?, island_region_key=?, "
                "island_region_function=?, animal_json=? WHERE user_id=? AND role=?",
                (
                    animal["name_cn"], day, animal["id"], animal.get("emoji", ""),
                    animal.get("name_en", ""), animal["species"], animal["personality"],
                    animal["region"], animal["region_key"], animal["region_function"],
                    json.dumps(animal, ensure_ascii=False),
                    user_id, role,
                ),
            )
            conn.execute(
                "DELETE FROM request_log WHERE user_id=? AND request_id LIKE ?",
                (user_id, f"life-diary-{role}-%"),
            )
            conn.execute("DELETE FROM life_diaries WHERE user_id=? AND role=?", (user_id, role))
    bump_version(user_id)
    return {
        "physical": get_companion(user_id, "physical"),
        "psychological": get_companion(user_id, "psychological"),
    }


def update_model_config(user_id: str, role: str, provider_id: str, model: str, api_key: str | None) -> dict[str, Any]:
    status = "mock" if provider_id == "mock" else ("not_tested" if api_key else "needs_key")
    with db() as conn:
        conn.execute(
            "UPDATE companions SET provider_id=?, model_name=?, model_status=? "
            "WHERE user_id=? AND role=?",
            (provider_id, model, status, user_id, role),
        )
    with _MEMORY_LOCK:
        key = (user_id, role)
        if api_key:
            _MEMORY_SECRETS[key] = api_key
        else:
            _MEMORY_SECRETS.pop(key, None)
    companion = get_companion(user_id, role) or {}
    return {
        "role": role,
        "provider_id": provider_id,
        "model": model,
        "model_status": companion.get("model_status", status),
    }


def connect_shared_deepseek(user_id: str, model: str, key: str) -> None:
    with _MEMORY_LOCK:
        with db() as conn:
            conn.execute(
                "UPDATE companions SET provider_id='deepseek', model_name=?, model_status='live' "
                "WHERE user_id=?", (model, user_id),
            )
        for role in ("physical", "psychological"):
            _MEMORY_SECRETS[user_id, role] = key


def set_model_status(user_id: str, role: str, status: str) -> None:
    with db() as conn:
        conn.execute(
            "UPDATE companions SET model_status=? WHERE user_id=? AND role=?",
            (status, user_id, role),
        )


def get_memory_secret(user_id: str, role: str) -> str | None:
    with _MEMORY_LOCK:
        return _MEMORY_SECRETS.get((user_id, role))


def default_deepseek_config() -> dict[str, str]:
    if os.getenv("MORI_COMPANION_DEFAULT_PROVIDER", "").strip() != "deepseek":
        return {}
    key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not key:
        return {}
    model = os.getenv("MORI_DEEPSEEK_MODEL", "").strip() or "deepseek-flash"
    return {"provider_id": "deepseek", "model": model, "api_key": key}


def provider_configs(user_id: str) -> dict[str, dict[str, Any]]:
    """构造发给模型服务的配置；密钥不写入日志，也不出现在业务响应里。"""
    configs: dict[str, dict[str, Any]] = {}
    with db() as conn:
        rows = conn.execute(
            "SELECT role, provider_id, model_name FROM companions WHERE user_id=?", (user_id,)
        ).fetchall()
    default = default_deepseek_config()
    for row in rows:
        role = row["role"]
        if not row["model_name"] and default:
            configs[role] = default.copy()
            continue
        secret = get_memory_secret(user_id, role)
        configs[role] = {
            "provider_id": row["provider_id"],
            "model": row["model_name"] or "default",
        }
        if secret:
            configs[role]["api_key"] = secret
    return configs


def save_book(
    user_id: str, role: str, chapters: list[dict[str, Any]],
    model_version: str | None = None, provider: str | None = None,
) -> None:
    """持久化人生书，并绑定归属（user_id+role）与生成它的模型版本/供应商。"""
    from . import COMPANION_SERVICE_VERSION, COMPANION_SERVICE_PROVIDER

    created = now_iso()
    with db() as conn:
        conn.execute(
            "INSERT INTO companion_books "
            "(user_id,role,chapters,status,model_version,provider,verified_date,created_at) "
            "VALUES (?,?,?,?,?,?,?,?) "
            "ON CONFLICT(user_id,role) DO UPDATE SET chapters=excluded.chapters, "
            "status=excluded.status, model_version=excluded.model_version, "
            "provider=excluded.provider, verified_date=excluded.verified_date",
            (
                user_id, role, json.dumps(chapters, ensure_ascii=False), "ready",
                model_version or COMPANION_SERVICE_VERSION,
                provider or COMPANION_SERVICE_PROVIDER,
                clock.local_date("Asia/Shanghai").isoformat(), created,
            ),
        )
        conn.execute(
            "UPDATE companions SET book_status='ready' WHERE user_id=? AND role=?",
            (user_id, role),
        )
        bump_version(user_id, conn)


def get_book(user_id: str, role: str) -> dict[str, Any]:
    """读取人生书；归属严格限定在 user_id+role，跨账号/跨搭子返回 empty。"""
    with db() as conn:
        row = conn.execute(
            "SELECT chapters,status,model_version,provider,verified_date,created_at "
            "FROM companion_books WHERE user_id=? AND role=?", (user_id, role)
        ).fetchone()
    if not row:
        return {
            "role": role, "status": "empty", "chapters": [],
            "owner_user_id": user_id, "model_version": None, "provider": None,
            "verified_date": None,
        }
    return {
        "role": role,
        "status": row["status"],
        "chapters": json.loads(row["chapters"]),
        "owner_user_id": user_id,  # 归属由查询条件保证，不暴露他人的 user_id
        "model_version": row["model_version"],
        "provider": row["provider"],
        "verified_date": row["verified_date"],
    }


# ---------- 搭子成长日记：生成日锚点 + 按天幂等 ----------

def life_day_info(user_id: str, role: str, day: str | None = None) -> dict[str, Any]:
    """Return growth metadata anchored to the companion's creation date."""
    target = date.fromisoformat(day or clock.local_date("Asia/Shanghai").isoformat())
    with db() as conn:
        row = conn.execute(
            "SELECT born_on, age FROM companions WHERE user_id=? AND role=?", (user_id, role)
        ).fetchone()
        born_raw = row["born_on"] if row else None
        age = int(row["age"]) if row else 18
        if not born_raw:
            earliest = conn.execute(
                "SELECT MIN(day) AS day FROM diaries "
                "WHERE user_id=? AND kind='ai' AND (role=? OR role IS NULL)",
                (user_id, role),
            ).fetchone()
            born_raw = (earliest["day"] if earliest and earliest["day"] else target.isoformat())
    born = date.fromisoformat(born_raw)
    day_index = max(0, (target - born).days)
    return {
        "day": target.isoformat(),
        "born_on": born.isoformat(),
        "day_index": day_index,
        "life_day": day_index + 1,
        "display_age": age + day_index // 365,
    }


def get_life_diary(user_id: str, role: str, day: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM life_diaries WHERE user_id=? AND role=? AND day=?",
            (user_id, role, day),
        ).fetchone()
    return dict(row) if row else None


def recent_life_diaries(user_id: str, role: str, before_day: str, limit: int = 7) -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            "SELECT day,title,summary,text FROM life_diaries "
            "WHERE user_id=? AND role=? AND day<? ORDER BY day DESC LIMIT ?",
            (user_id, role, before_day, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def upsert_life_diary(
    user_id: str,
    role: str,
    info: dict[str, Any],
    result: dict[str, Any],
    *,
    diary_id: str,
    message_id: str,
) -> dict[str, Any]:
    created = now_iso()
    with db() as conn:
        conn.execute(
            "INSERT INTO life_diaries "
            "(user_id,role,day,born_on,day_index,life_day,display_age,title,summary,text,source,"
            "summary_source,mode_used,model_version,diary_id,message_id,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(user_id,role,day) DO UPDATE SET "
            "born_on=excluded.born_on, day_index=excluded.day_index, life_day=excluded.life_day, "
            "display_age=excluded.display_age, title=excluded.title, summary=excluded.summary, "
            "text=excluded.text, source=excluded.source, summary_source=excluded.summary_source, "
            "mode_used=excluded.mode_used, model_version=excluded.model_version, "
            "diary_id=excluded.diary_id, message_id=excluded.message_id",
            (
                user_id, role, info["day"], info["born_on"], info["day_index"],
                info["life_day"], info["display_age"], result["title"], result["summary"],
                result["text"], result.get("source", "template"), result.get("source", "template"),
                result.get("mode_used", "mock"), result.get("model_used"), diary_id, message_id, created,
            ),
        )
    return get_life_diary(user_id, role, info["day"])  # type: ignore[return-value]


def island_signals(user_id: str, day: str) -> dict[str, Any]:
    """Safe aggregated signals for 森屿岛; never includes task titles or diary text."""
    rows = tasks_in_window(user_id, day, day)
    done = [r for r in rows if r.get("status") == "completed"]
    titles = " ".join(str(r.get("title") or "") for r in done)

    def has(*words: str) -> bool:
        return any(word in titles for word in words)

    mood_rows = list_diaries(user_id, kind="psychological", origin="user")
    return {
        "day": day,
        "exercise_done": has("运动", "跑步", "晨跑", "慢跑", "散步", "步行", "训练", "步数", "健身"),
        "water_done": has("喝水", "饮水"),
        "sleep_done": has("睡眠", "睡觉", "早睡", "作息"),
        "mood_recorded": any(str(r.get("day")) == day for r in mood_rows),
    }


# ---------- 消息 / 请求去重 ----------

def add_messages(user_id: str, mode: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    stored: list[dict[str, Any]] = []
    with db() as conn:
        for msg in messages:
            row = {
                "id": new_id("msg"),
                "speaker": msg["speaker"],
                "text": msg["text"],
                "created_at": msg.get("created_at") or now_iso(),
                "mood": msg.get("mood") or "neutral",
                "topic_id": msg.get("topic_id"),
            }
            conn.execute(
                "INSERT INTO messages (id,user_id,mode,speaker,text,created_at,mood,topic_id) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    row["id"], user_id, mode, row["speaker"], row["text"],
                    row["created_at"], row["mood"], row["topic_id"],
                ),
            )
            stored.append(row)
        bump_version(user_id, conn)
    return stored


def list_messages(user_id: str, mode: str) -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            "SELECT id,speaker,text,created_at,mood,topic_id FROM messages "
            "WHERE user_id=? AND mode=? ORDER BY rowid",
            (user_id, mode),
        ).fetchall()
    return [dict(r) for r in rows]


def get_turn_response(user_id: str, request_id: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT response_json FROM request_log WHERE user_id=? AND request_id=?",
            (user_id, request_id),
        ).fetchone()
    return json.loads(row["response_json"]) if row else None


def save_turn_response(user_id: str, request_id: str, mode: str, payload: dict[str, Any]) -> None:
    with db() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO request_log (user_id,request_id,mode,response_json,created_at) "
            "VALUES (?,?,?,?,?)",
            (user_id, request_id, mode, json.dumps(payload, ensure_ascii=False), now_iso()),
        )


# ---------- 日记 ----------

DIARY_FIELDS = {
    "id", "kind", "origin", "role", "title", "body", "day", "status",
    "readonly", "use_in_chat", "archive_tag", "is_example",
}
TASK_FIELDS = {
    "id", "scope", "horizon", "title", "due_date", "status", "confirmed_on", "parent_id",
}


def _diary(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    d = {k: v for k, v in dict(row).items() if k in DIARY_FIELDS}
    d["readonly"] = bool(d["readonly"])
    d["use_in_chat"] = bool(d["use_in_chat"])
    d["is_example"] = bool(d.get("is_example"))
    return d


def create_diary(
    user_id: str,
    kind: str,
    origin: str,
    title: str,
    body: str,
    day: str,
    status: str,
    readonly: bool,
    use_in_chat: bool,
    role: str | None = None,
    archive_tag: str | None = None,
    is_example: bool = False,
) -> dict[str, Any]:
    diary_id = new_id("diy")
    with db() as conn:
        conn.execute(
            "INSERT INTO diaries "
            "(id,user_id,kind,origin,role,title,body,day,status,readonly,use_in_chat,archive_tag,is_example,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                diary_id, user_id, kind, origin, role, title, body, day, status,
                int(readonly), int(use_in_chat), archive_tag, int(is_example), now_iso(),
            ),
        )
        bump_version(user_id, conn)
    return get_diary(user_id, diary_id)  # type: ignore[return-value]


def get_diary(user_id: str, diary_id: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM diaries WHERE id=? AND user_id=?", (diary_id, user_id)
        ).fetchone()
    return _diary(row) if row else None


def list_diaries(
    user_id: str,
    kind: str | None = None,
    role: str | None = None,
    origin: str | None = None,
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM diaries WHERE user_id=?"
    params: list[Any] = [user_id]
    if kind:
        sql += " AND kind=?"
        params.append(kind)
    if role:
        sql += " AND role=?"
        params.append(role)
    if origin:
        sql += " AND origin=?"
        params.append(origin)
    sql += " ORDER BY day DESC, created_at DESC"
    with db() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_diary(r) for r in rows]


def update_diary(user_id: str, diary_id: str, changes: dict[str, Any]) -> dict[str, Any] | None:
    allowed = {"title", "body", "status", "use_in_chat"}
    updates = {k: v for k, v in changes.items() if k in allowed and v is not None}
    if not updates:
        return get_diary(user_id, diary_id)
    if "use_in_chat" in updates:
        updates["use_in_chat"] = int(updates["use_in_chat"])
    sets = ", ".join(f"{k}=?" for k in updates)
    with db() as conn:
        conn.execute(
            f"UPDATE diaries SET {sets} WHERE id=? AND user_id=?",
            [*updates.values(), diary_id, user_id],
        )
        bump_version(user_id, conn)
    return get_diary(user_id, diary_id)


def approved_memory(user_id: str) -> list[dict[str, Any]]:
    """只有用户确认且明确允许用于对话的个人条目才能跨会话复用。"""
    with db() as conn:
        rows = conn.execute(
            "SELECT title,body,kind,day,archive_tag FROM diaries "
            "WHERE user_id=? AND origin='user' AND status='confirmed' AND use_in_chat=1 "
            "ORDER BY day DESC LIMIT 20",
            (user_id,),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------- 任务 ----------

def _task(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in dict(row).items() if k in TASK_FIELDS}


def create_task(
    user_id: str, scope: str, horizon: str, title: str, due_date: str, parent_id: str | None
) -> dict[str, Any]:
    task_id = new_id("tsk")
    with db() as conn:
        conn.execute(
            "INSERT INTO tasks (id,user_id,scope,horizon,title,due_date,status,parent_id,created_at) "
            "VALUES (?,?,?,?,?,?, 'pending', ?,?)",
            (task_id, user_id, scope, horizon, title, due_date, parent_id, now_iso()),
        )
        bump_version(user_id, conn)
    return get_task(user_id, task_id)  # type: ignore[return-value]


def get_task(user_id: str, task_id: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM tasks WHERE id=? AND user_id=?", (task_id, user_id)
        ).fetchone()
    return _task(row) if row else None


def list_tasks(user_id: str, scope: str | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM tasks WHERE user_id=?"
    params: list[Any] = [user_id]
    if scope:
        sql += " AND scope=?"
        params.append(scope)
    sql += " ORDER BY due_date, created_at"
    with db() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_task(r) for r in rows]


def tasks_in_window(user_id: str, start: str, end: str, scope: str | None = None) -> list[dict[str, Any]]:
    """本周期任务：待处理按到期日、已确认按 confirmed_on（确认操作选择的日期）。"""
    sql = (
        "SELECT * FROM tasks WHERE user_id=? AND ("
        "(status='pending' AND due_date BETWEEN ? AND ?) OR "
        "(status IN ('completed','skipped') AND confirmed_on BETWEEN ? AND ?))"
    )
    params: list[Any] = [user_id, start, end, start, end]
    if scope:
        sql += " AND scope=?"
        params.append(scope)
    sql += " ORDER BY COALESCE(confirmed_on,due_date), created_at"
    with db() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_task(r) for r in rows]


def pending_today(user_id: str, today: str, scope: str | None = None) -> list[dict[str, Any]]:
    # 今日提示只选当前日期且对应范围的待处理项。
    sql = "SELECT * FROM tasks WHERE user_id=? AND status='pending' AND due_date=?"
    params: list[Any] = [user_id, today]
    if scope:
        sql += " AND scope=?"
        params.append(scope)
    sql += " ORDER BY due_date, created_at"
    with db() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_task(r) for r in rows]


def get_task_event(user_id: str, event_id: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM task_events WHERE event_id=? AND user_id=?", (event_id, user_id)
        ).fetchone()
    return dict(row) if row else None


def get_task_event_any(event_id: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute("SELECT * FROM task_events WHERE event_id=?", (event_id,)).fetchone()
    return dict(row) if row else None


def confirm_task(
    user_id: str, task_id: str, event_id: str, status: str, confirmed_on: str, response: dict[str, Any]
) -> dict[str, Any]:
    with db() as conn:
        conn.execute(
            "INSERT INTO task_events "
            "(event_id,user_id,task_id,status,confirmed_on,response_json,created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (event_id, user_id, task_id, status, confirmed_on, json.dumps(response, ensure_ascii=False), now_iso()),
        )
        # 只更新被确认的这一条；长期父任务不因子任务完成而自动达成。
        conn.execute(
            "UPDATE tasks SET status=?, confirmed_on=? WHERE id=? AND user_id=?",
            (status, confirmed_on, task_id, user_id),
        )
        bump_version(user_id, conn)
    return response


# ---------- 手账正文与待办转计划（第七轮 · 目标与报告） ----------

def journals_in_window(user_id: str, start: str, end: str) -> list[dict[str, Any]]:
    """账户内已保存手账正文（按 day 窗口），用于心理报告聚合。

    只返回本账户、已落库的手账；示例/仿真数据不通过本通道进入报告统计。
    """
    with db() as conn:
        rows = conn.execute(
            "SELECT id,day,role,summary,feelings,todos_json,mode_used,companion_message "
            "FROM journal_entries WHERE user_id=? AND day BETWEEN ? AND ? ORDER BY day,rowid",
            (user_id, start, end),
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["todos"] = json.loads(row["todos_json"])
        result.append(item)
    return result


def get_todo_plan(user_id: str, entry_id: str, todo_id: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM todo_plans WHERE user_id=? AND entry_id=? AND todo_id=?",
            (user_id, entry_id, todo_id),
        ).fetchone()
    return dict(row) if row else None


def create_plan_from_todo(
    user_id: str, entry_id: str, todo_id: str, scope: str, title: str, due_date: str
) -> tuple[dict[str, Any], bool]:
    """把一条已保存手账待办转成短期任务。

    以 (user_id, entry_id, todo_id) 为幂等键：重复调用只创建一次，返回 (task, created)。
    同一事务内完成“查重 + 建任务 + 记映射”，避免并发重复创建。
    """
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT task_id FROM todo_plans WHERE user_id=? AND entry_id=? AND todo_id=?",
            (user_id, entry_id, todo_id),
        ).fetchone()
        if existing:
            row = conn.execute(
                "SELECT * FROM tasks WHERE id=? AND user_id=?",
                (existing["task_id"], user_id),
            ).fetchone()
            return _task(row), False  # type: ignore[arg-type]
        task_id = new_id("tsk")
        conn.execute(
            "INSERT INTO tasks (id,user_id,scope,horizon,title,due_date,status,parent_id,created_at) "
            "VALUES (?,?,?,?,?,?, 'pending', NULL, ?)",
            (task_id, user_id, scope, "short", title, due_date, now_iso()),
        )
        conn.execute(
            "INSERT INTO todo_plans (user_id,entry_id,todo_id,task_id,created_at) VALUES (?,?,?,?,?)",
            (user_id, entry_id, todo_id, task_id, now_iso()),
        )
        bump_version(user_id, conn)
        row = conn.execute("SELECT * FROM tasks WHERE id=? AND user_id=?", (task_id, user_id)).fetchone()
    return _task(row), True  # type: ignore[arg-type]


# ---------- 穿戴记录 ----------

def import_wearables(user_id: str, records: list[dict[str, Any]]) -> tuple[int, int, int]:
    accepted = 0
    updated = 0
    unchanged = 0
    with db() as conn:
        for rec in records:
            external = rec.get("external_id")
            dedupe = (
                f"ext:{external}" if external else
                f"key:{rec['day']}|{rec['metric_key']}|{rec['source']}|{rec['source_name']}"
            )
            existing = conn.execute(
                "SELECT id,value,unit FROM wearable_records WHERE user_id=? AND dedupe_key=?",
                (user_id, dedupe),
            ).fetchone()
            encoded = json.dumps(rec.get("value"), ensure_ascii=False)
            data_kind = rec.get("data_kind") or ("missing" if rec.get("missing") else "observed")
            provenance = (
                rec.get("collected_at"), rec.get("timezone"),
                rec.get("authorization_scope"), rec.get("data_type"), data_kind,
            )
            if existing:
                conn.execute(
                    "UPDATE wearable_records SET value=?, unit=?, source_name=?, external_id=?, day=?, metric_key=?, "
                    "collected_at=?, timezone=?, authorization_scope=?, data_type=?, data_kind=? WHERE id=?",
                    (
                        encoded, rec.get("unit"), rec["source_name"], external,
                        rec["day"], rec["metric_key"], *provenance, existing["id"],
                    ),
                )
                if existing["value"] != encoded or existing["unit"] != rec.get("unit"):
                    updated += 1
                else:
                    unchanged += 1
            else:
                conn.execute(
                    "INSERT INTO wearable_records "
                    "(id,user_id,day,metric_key,value,unit,source,source_name,external_id,dedupe_key,"
                    "collected_at,timezone,authorization_scope,data_type,data_kind,created_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        new_id("wr"), user_id, rec["day"], rec["metric_key"], encoded,
                        rec.get("unit"), rec["source"], rec["source_name"], external, dedupe,
                        *provenance, now_iso(),
                    ),
                )
                accepted += 1
        if accepted or updated:
            bump_version(user_id, conn)
    return accepted, updated, unchanged


def list_wearables(user_id: str, start: str, end: str) -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM wearable_records WHERE user_id=? AND day BETWEEN ? AND ? ORDER BY day, metric_key",
            (user_id, start, end),
        ).fetchall()
    result = []
    for row in rows:
        r = dict(row)
        r["value"] = json.loads(r["value"]) if r["value"] is not None else None
        result.append(r)
    return result


# 第 08 轮：设备可导出的生理/心理指标清单。心理指标读不到时明确标记「暂无记录」，
# 不编造数值，也不与示例数据混淆。
WEARABLE_METRICS: tuple[tuple[str, str, str], ...] = (
    ("steps", "步数", "physical"),
    ("sleep", "睡眠", "physical"),
    ("activity", "运动", "physical"),
    ("heart_rate", "心率", "physical"),
    ("blood_oxygen", "血氧", "physical"),
    ("mood", "情绪", "psychological"),
    ("stress", "压力", "psychological"),
    ("vitality", "元气", "psychological"),
)


def wearable_metrics_inventory(user_id: str, start: str, end: str) -> list[dict[str, Any]]:
    """逐项返回指标可用性；只认真实穿戴记录，心理指标无来源一律「暂无记录」。"""
    records = list_wearables(user_id, start, end)
    aliases = {"sleep_minutes": "sleep", "spo2_percent": "blood_oxygen", "stress_index": "stress"}
    by_key: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        if rec.get("source") != "wearable":
            continue
        key = rec["metric_key"]
        by_key.setdefault(aliases.get(key, key), []).append(rec)
    result: list[dict[str, Any]] = []
    for key, label, scope in WEARABLE_METRICS:
        items = by_key.get(key, [])
        real = items if items else []
        latest = max(real, key=lambda r: r.get("collected_at") or r["day"]) if real else None
        result.append({
            "metric_key": key,
            "label": label,
            "scope": scope,
            "available": bool(real),
            "value": latest.get("value") if latest else None,
            "unit": latest.get("unit") if latest else None,
            "source_name": latest.get("source_name") if latest else None,
            "collected_at": latest.get("collected_at") if latest else None,
            "timezone": latest.get("timezone") if latest else None,
            "authorization_scope": latest.get("authorization_scope") if latest else None,
            "data_type": latest.get("data_type") if latest else None,
            "display": (f"{latest['value']}{latest.get('unit') or ''}" if latest and latest.get("value") is not None else "暂无记录"),
        })
    return result


# ---------- 话题 / 小家 ----------

def list_topics(user_id: str | None = None) -> list[dict[str, Any]]:
    sql = (
        "SELECT id,title,summary,source,source_name,url,published_at,reason,external_id,fetched_at,demo,topic FROM topics "
    )
    params: list[Any] = []
    if user_id:
        sql += (
            "WHERE id NOT IN (SELECT topic_id FROM topic_feedback "
            "WHERE user_id=? AND feedback='not_interested') "
        )
        params.append(user_id)
    sql += "ORDER BY demo DESC, published_at DESC"
    with db() as conn:
        rows = conn.execute(sql, params).fetchall()
    result = [dict(r) for r in rows]
    for item in result:
        item["demo"] = bool(item["demo"])
        # 真实 GitHub 候选（有 github.com 原链接且非示例）与新闻示例清晰可区分。
        if item["source"] == "github" and item.get("url", "").startswith("https://github.com/") and not item["demo"]:
            item["source_kind"] = "real_github"
        elif item["source"] == "news" or item["demo"]:
            item["source_kind"] = "example"
        else:
            item["source_kind"] = "real"
    return result


def add_topic(
    topic_id: str,
    title: str,
    summary: str,
    source: str,
    source_name: str,
    url: str | None,
    published_at: str | None,
    demo: bool,
    reason: str | None = None,
    external_id: str | None = None,
    fetched_at: str | None = None,
) -> dict[str, Any]:
    with db() as conn:
        # 同一外部来源（external_id）只保留一条，避免重复推送。
        if external_id:
            dup = conn.execute(
                "SELECT id FROM topics WHERE external_id=? AND id<>?", (external_id, topic_id)
            ).fetchone()
            if dup:
                row = conn.execute(
                    "SELECT * FROM topics WHERE id=?", (dup["id"],)
                ).fetchone()
                return _topic_row(row)
        conn.execute(
            "INSERT INTO topics (id,title,summary,source,source_name,url,published_at,reason,external_id,fetched_at,demo,user_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL) "
            "ON CONFLICT(id) DO UPDATE SET title=excluded.title, summary=excluded.summary, "
            "source=excluded.source, source_name=excluded.source_name, url=excluded.url, "
            "published_at=excluded.published_at, reason=excluded.reason, external_id=excluded.external_id, "
            "fetched_at=excluded.fetched_at, demo=excluded.demo",
            (topic_id, title, summary, source, source_name, url, published_at,
             reason, external_id, fetched_at, int(demo)),
        )
        row = conn.execute("SELECT * FROM topics WHERE id=?", (topic_id,)).fetchone()
    return _topic_row(row)


def _topic_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    demo = bool(data["demo"])
    source, url = data["source"], data.get("url") or ""
    if source == "github" and url.startswith("https://github.com/") and not demo:
        source_kind = "real_github"
    elif source == "news" or demo:
        source_kind = "example"
    else:
        source_kind = "real"
    return {
        "id": data["id"], "title": data["title"], "summary": data["summary"],
        "source": source, "source_name": data["source_name"], "url": data.get("url"),
        "published_at": data.get("published_at"), "reason": data.get("reason"),
        "external_id": data.get("external_id"), "fetched_at": data.get("fetched_at"),
        "demo": demo, "source_kind": source_kind,
    }


def mark_topic_feedback(user_id: str, topic_id: str, feedback: str) -> None:
    with db() as conn:
        conn.execute(
            "INSERT INTO topic_feedback (user_id,topic_id,feedback,created_at) VALUES (?,?,?,?) "
            "ON CONFLICT(user_id,topic_id) DO UPDATE SET feedback=excluded.feedback, "
            "created_at=excluded.created_at",
            (user_id, topic_id, feedback, now_iso()),
        )


def get_room(user_id: str) -> dict[str, str]:
    with db() as conn:
        row = conn.execute("SELECT * FROM room WHERE user_id=?", (user_id,)).fetchone()
    if not row:
        return {"physical_outfit": "", "psychological_outfit": ""}
    return {
        "physical_outfit": row["physical_outfit"],
        "psychological_outfit": row["psychological_outfit"],
    }


def set_room(user_id: str, physical_outfit: str, psychological_outfit: str) -> dict[str, str]:
    with db() as conn:
        conn.execute(
            "UPDATE room SET physical_outfit=?, psychological_outfit=? WHERE user_id=?",
            (physical_outfit, psychological_outfit, user_id),
        )
    return get_room(user_id)


def get_watch_paused(user_id: str) -> bool:
    with db() as conn:
        row = conn.execute("SELECT paused FROM watch_state WHERE user_id=?", (user_id,)).fetchone()
    return bool(row["paused"]) if row else False


def set_watch_paused(user_id: str, paused: bool) -> bool:
    with db() as conn:
        conn.execute(
            "INSERT INTO watch_state (user_id,paused) VALUES (?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET paused=excluded.paused",
            (user_id, int(paused)),
        )
    return get_watch_paused(user_id)


# ---------- 报告缓存（带数据版本，保证次日确认结果自动带出） ----------

def get_report_cache(user_id: str, period: str, scope: str, anchor: str, version: int) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT payload FROM report_cache WHERE user_id=? AND period=? AND scope=? "
            "AND anchor=? AND data_version=?",
            (user_id, period, scope, anchor, version),
        ).fetchone()
    return json.loads(row["payload"]) if row else None


def set_report_cache(
    user_id: str, period: str, scope: str, anchor: str, version: int, payload: dict[str, Any]
) -> None:
    with db() as conn:
        conn.execute(
            "INSERT INTO report_cache (user_id,period,scope,anchor,data_version,payload,generated_at) "
            "VALUES (?,?,?,?,?,?,?) ON CONFLICT(user_id,period,scope,anchor) DO UPDATE SET "
            "data_version=excluded.data_version, payload=excluded.payload, generated_at=excluded.generated_at",
            (user_id, period, scope, anchor, version, json.dumps(payload, ensure_ascii=False), now_iso()),
        )


# ---------- 数据授权：只有与私聊分开、用户主动授权的摘要才可共享 ----------

def create_shared_summary(
    user_id: str, scope: str, title: str, body: str, audiences: list[str]
) -> dict[str, Any]:
    summary_id = new_id("sum")
    created = now_iso()
    grants: list[dict[str, Any]] = []
    with db() as conn:
        conn.execute(
            "INSERT INTO shared_summaries (id,user_id,scope,title,body,revoked,created_at) "
            "VALUES (?,?,?,?,?,0,?)",
            (summary_id, user_id, scope, title, body, created),
        )
        for audience in audiences:
            auth = {
                "id": new_id("aut"), "user_id": user_id, "scope": scope,
                "audience": audience, "summary_id": summary_id, "status": "active",
                "note": None, "granted_at": created, "revoked_at": None,
                "created_at": created,
            }
            grants.append(auth)
            conn.execute(
                "INSERT INTO authorizations "
                "(id,user_id,scope,audience,summary_id,status,note,granted_at,revoked_at,created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (auth["id"], user_id, scope, audience, summary_id, "active", None, created, None, created),
            )
        bump_version(user_id, conn)
    clear_retrieval_cache(user_id, scope)
    return {
        "id": summary_id, "user_id": user_id, "scope": scope, "title": title,
        "body": body, "revoked": False, "created_at": created, "authorizations": grants,
    }


def list_shared_summaries(user_id: str) -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            "SELECT id,user_id,scope,title,body,revoked,created_at FROM shared_summaries "
            "WHERE user_id=? ORDER BY created_at DESC", (user_id,)
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["revoked"] = bool(item["revoked"])
        item["authorizations"] = [
            _authorization(a) for a in list_authorizations(user_id, summary_id=item["id"])
        ]
        result.append(item)
    return result


def get_shared_summary(user_id: str, summary_id: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT id,user_id,scope,title,body,revoked,created_at FROM shared_summaries "
            "WHERE id=? AND user_id=?", (summary_id, user_id)
        ).fetchone()
    if not row:
        return None
    item = dict(row)
    item["revoked"] = bool(item["revoked"])
    return item


def _authorization(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in dict(row).items() if k != "user_id"}


def list_authorizations(
    user_id: str, summary_id: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM authorizations WHERE user_id=?"
    params: list[Any] = [user_id]
    if summary_id:
        sql += " AND summary_id=?"
        params.append(summary_id)
    if status:
        sql += " AND status=?"
        params.append(status)
    sql += " ORDER BY created_at DESC"
    with db() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_authorization(r) for r in rows]


def get_authorization(user_id: str, auth_id: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM authorizations WHERE id=? AND user_id=?", (auth_id, user_id)
        ).fetchone()
    return _authorization(row) if row else None


def create_authorization(
    user_id: str, scope: str, audience: str, summary_id: str | None, note: str | None
) -> dict[str, Any]:
    if summary_id:
        summary = get_shared_summary(user_id, summary_id)
        if not summary or summary["revoked"]:
            # 回收站中的摘要允许在恢复前重新授权，否则永远无法恢复。
            payload = _recycle_payload(user_id, summary_id, "summary")
            summary = {"scope": payload.get("scope", scope)} if payload else None
        if not summary:
            raise LookupError("summary_not_found")
        if summary["scope"] != scope:
            raise ValueError("scope_mismatch")
    created = now_iso()
    auth = {
        "id": new_id("aut"), "user_id": user_id, "scope": scope, "audience": audience,
        "summary_id": summary_id, "status": "active", "note": note,
        "granted_at": created, "revoked_at": None, "created_at": created,
    }
    with db() as conn:
        conn.execute(
            "INSERT INTO authorizations "
            "(id,user_id,scope,audience,summary_id,status,note,granted_at,revoked_at,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (auth["id"], user_id, scope, audience, summary_id, "active", note, created, None, created),
        )
        bump_version(user_id, conn)
    clear_retrieval_cache(user_id, scope)
    return _authorization(auth)


def _change_authorization(user_id: str, auth_id: str, status: str) -> dict[str, Any] | None:
    current = get_authorization(user_id, auth_id)
    if not current:
        return None
    at = now_iso()
    with db() as conn:
        conn.execute(
            "UPDATE authorizations SET status=?, revoked_at=? WHERE id=? AND user_id=?",
            (status, at, auth_id, user_id),
        )
        bump_version(user_id, conn)
    clear_retrieval_cache(user_id, current["scope"], auth_id)
    return get_authorization(user_id, auth_id)


def revoke_authorization(user_id: str, auth_id: str) -> dict[str, Any] | None:
    return _change_authorization(user_id, auth_id, "revoked")


def reject_authorization(user_id: str, auth_id: str) -> dict[str, Any] | None:
    return _change_authorization(user_id, auth_id, "rejected")


def revoke_shared_summary(user_id: str, summary_id: str) -> dict[str, Any] | None:
    summary = get_shared_summary(user_id, summary_id)
    if not summary:
        return None
    with db() as conn:
        conn.execute("UPDATE shared_summaries SET revoked=1 WHERE id=? AND user_id=?", (summary_id, user_id))
        conn.execute(
            "UPDATE authorizations SET status='revoked', revoked_at=? "
            "WHERE user_id=? AND summary_id=? AND status='active'",
            (now_iso(), user_id, summary_id),
        )
        bump_version(user_id, conn)
    clear_retrieval_cache(user_id, summary["scope"])
    return get_shared_summary(user_id, summary_id)


def active_summaries(user_id: str, scope: str, audience: str) -> list[dict[str, Any]]:
    """唯一的跨场景素材来源：已授权且未撤回的独立摘要。"""
    with db() as conn:
        rows = conn.execute(
            "SELECT s.id,s.scope,s.title,s.body,s.created_at,a.id AS authorization_id "
            "FROM authorizations a JOIN shared_summaries s ON s.id=a.summary_id "
            "WHERE a.user_id=? AND s.user_id=? AND a.scope=? AND a.audience=? "
            "AND a.status='active' AND s.revoked=0 ORDER BY s.created_at DESC",
            (user_id, user_id, scope, audience),
        ).fetchall()
    return [dict(r) for r in rows]


def get_retrieval_cache(user_id: str, cache_key: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT payload FROM retrieval_cache WHERE user_id=? AND cache_key=?",
            (user_id, cache_key),
        ).fetchone()
    return json.loads(row["payload"]) if row else None


def set_retrieval_cache(
    user_id: str, cache_key: str, payload: dict[str, Any], scope: str | None, authorization_id: str | None
) -> None:
    with db() as conn:
        conn.execute(
            "INSERT INTO retrieval_cache (user_id,cache_key,payload,scope,authorization_id,created_at) "
            "VALUES (?,?,?,?,?,?) ON CONFLICT(user_id,cache_key) DO UPDATE SET "
            "payload=excluded.payload, scope=excluded.scope, "
            "authorization_id=excluded.authorization_id, created_at=excluded.created_at",
            (user_id, cache_key, json.dumps(payload, ensure_ascii=False), scope, authorization_id, now_iso()),
        )


def clear_retrieval_cache(
    user_id: str, scope: str | None = None, authorization_id: str | None = None
) -> int:
    """授权变更后按用户整体失效：跨场景缓存键含 group/watch 等 scope，不能只删同 scope。"""
    with db() as conn:
        cursor = conn.execute("DELETE FROM retrieval_cache WHERE user_id=?", (user_id,))
        return cursor.rowcount


# ---------- 一次性提醒 ----------

def _reminder(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    item["consent"] = bool(item["consent"])
    return item


def create_reminder(
    user_id: str, task_id: str, title: str, trigger_at: str, timezone_name: str,
    consent: bool, frequency: str, note: str | None,
) -> dict[str, Any]:
    reminder_id = new_id("rem")
    with db() as conn:
        conn.execute(
            "INSERT INTO reminders "
            "(id,user_id,task_id,title,trigger_at,timezone,consent,frequency,status,revision,note,created_at,closed_at) "
            "VALUES (?,?,?,?,?,?,?,?, 'scheduled',0,?,?,NULL)",
            (
                reminder_id, user_id, task_id, title, trigger_at, timezone_name,
                int(consent), frequency, note, now_iso(),
            ),
        )
        bump_version(user_id, conn)
    return get_reminder(user_id, reminder_id)  # type: ignore[return-value]


def get_reminder(user_id: str, reminder_id: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM reminders WHERE id=? AND user_id=?", (reminder_id, user_id)
        ).fetchone()
    return _reminder(row) if row else None


def list_reminders(user_id: str) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM reminders WHERE user_id=? ORDER BY trigger_at, created_at", (user_id,)
        ).fetchall()
        for row in rows:
            item = _reminder(row)
            events = conn.execute(
                "SELECT event_type,detail,occurred_at FROM reminder_events "
                "WHERE user_id=? AND reminder_id=? ORDER BY occurred_at",
                (user_id, item["id"]),
            ).fetchall()
            item["events"] = [dict(e) for e in events]
            result.append(item)
    return result


def set_reminder_status(
    user_id: str, reminder_id: str, status: str, *, bump_revision: bool = False
) -> dict[str, Any] | None:
    current = get_reminder(user_id, reminder_id)
    if not current:
        return None
    column = ""
    if status in ("closed", "skipped"):
        column = ", closed_at=?"
    revision_sql = ", revision=revision+1" if bump_revision else ""
    params: list[Any] = [status]
    if column:
        params.append(now_iso())
    params.extend([reminder_id, user_id])
    with db() as conn:
        conn.execute(
            f"UPDATE reminders SET status=?{column}{revision_sql} WHERE id=? AND user_id=?",
            params,
        )
        bump_version(user_id, conn)
    return get_reminder(user_id, reminder_id)


def reschedule_reminder(user_id: str, reminder_id: str, trigger_at: str) -> dict[str, Any] | None:
    current = get_reminder(user_id, reminder_id)
    if not current:
        return None
    with db() as conn:
        conn.execute(
            "UPDATE reminders SET trigger_at=?, status='scheduled', revision=revision+1 WHERE id=? AND user_id=?",
            (trigger_at, reminder_id, user_id),
        )
        bump_version(user_id, conn)
    return get_reminder(user_id, reminder_id)


def parse_local(value: str, timezone_name: str) -> datetime:
    text = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=clock.zone_of(timezone_name))
    return parsed.astimezone(clock.zone_of(timezone_name))


def due_reminders(user_id: str, user: dict[str, Any]) -> list[dict[str, Any]]:
    now = user_now(user)
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM reminders WHERE user_id=? AND status='scheduled' AND consent=1",
            (user_id,),
        ).fetchall()
    due = []
    for row in rows:
        item = _reminder(row)
        try:
            when = parse_local(item["trigger_at"], item["timezone"])
        except (ValueError, TypeError):
            continue
        if when <= now:
            due.append(item)
    return due


def record_reminder_event(
    user_id: str, reminder: dict[str, Any], event_type: str, detail: str | None = None
) -> bool:
    """返回 True 表示首次记录；同一提醒同一天只触发一次。"""
    day = reminder["trigger_at"][:10]
    event_key = (
        f"{reminder['id']}|{event_type}|{day}|{reminder.get('revision', 0)}|{detail or ''}"
    )
    with db() as conn:
        cursor = conn.execute(
            "INSERT OR IGNORE INTO reminder_events "
            "(event_key,user_id,reminder_id,task_id,event_type,detail,occurred_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (event_key, user_id, reminder["id"], reminder["task_id"], event_type, detail, now_iso()),
        )
        inserted = cursor.rowcount > 0
        if inserted and event_type == "triggered":
            conn.execute(
                "UPDATE reminders SET status='triggered', revision=revision+1 WHERE id=? AND user_id=?",
                (reminder["id"], user_id),
            )
    return inserted


# ---------- 记忆删除 / 30 天回收站 ----------

def _memory_snapshot(user_id: str, kind: str, ref_id: str) -> dict[str, Any] | None:
    if kind == "diary":
        item = get_diary(user_id, ref_id)
        return item
    if kind == "summary":
        item = get_shared_summary(user_id, ref_id)
        if item:
            item["authorizations"] = list_authorizations(user_id, summary_id=ref_id)
        return item
    if kind == "chat":
        return {"mode": ref_id, "items": list_messages(user_id, ref_id)}
    return None


def list_memories(user_id: str) -> list[dict[str, Any]]:
    """当前账户可管理的记忆列表（日记 / 授权摘要 / 各会话聊天），供 App 逐条操作。"""
    items: list[dict[str, Any]] = []
    with db() as conn:
        for row in conn.execute(
            "SELECT id,title,body,origin,kind,created_at FROM diaries "
            "WHERE user_id=? ORDER BY day DESC, created_at DESC",
            (user_id,),
        ):
            items.append({
                "kind": "diary", "ref_id": row["id"],
                "label": row["title"] or "(无标题日记)",
                "detail": f"{row['kind']}/{row['origin']}: {(row['body'] or '')[:60]}",
                "source": "本人记录" if row["origin"] == "user" else "AI 日记",
                "created_at": row["created_at"],
            })
        for row in conn.execute(
            "SELECT id,title,scope,revoked,created_at FROM shared_summaries "
            "WHERE user_id=? ORDER BY created_at DESC",
            (user_id,),
        ):
            items.append({
                "kind": "summary", "ref_id": row["id"],
                "label": row["title"] or "(授权摘要)",
                "detail": f"{row['scope']}{'/已停用' if row['revoked'] else ''}",
                "source": "授权摘要",
                "created_at": row["created_at"],
            })
        for row in conn.execute(
            "SELECT mode, COUNT(*) AS n, MIN(created_at) AS created_at "
            "FROM messages WHERE user_id=? GROUP BY mode ORDER BY mode",
            (user_id,),
        ):
            items.append({
                "kind": "chat", "ref_id": row["mode"],
                "label": f"{row['mode']} 会话",
                "detail": f"{row['n']} 条消息",
                "source": "会话",
                "created_at": row["created_at"],
            })
    return items


def delete_memory(user_id: str, kind: str, ref_id: str, label: str) -> dict[str, Any] | None:
    payload = _memory_snapshot(user_id, kind, ref_id)
    if payload is None:
        return None
    recycle_id = new_id("mem")
    deleted = now_iso()
    purge = clock.purge_after_iso(30)
    with db() as conn:
        conn.execute(
            "INSERT INTO memory_recycle (id,user_id,kind,ref_id,label,payload,deleted_at,purge_after) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (recycle_id, user_id, kind, ref_id, label, json.dumps(payload, ensure_ascii=False), deleted, purge),
        )
        if kind == "diary":
            conn.execute("DELETE FROM diaries WHERE id=? AND user_id=?", (ref_id, user_id))
        elif kind == "summary":
            conn.execute("UPDATE shared_summaries SET revoked=1 WHERE id=? AND user_id=?", (ref_id, user_id))
            conn.execute(
                "UPDATE authorizations SET status='revoked', revoked_at=? "
                "WHERE user_id=? AND summary_id=? AND status='active'",
                (deleted, user_id, ref_id),
            )
        elif kind == "chat":
            conn.execute("DELETE FROM messages WHERE user_id=? AND mode=?", (user_id, ref_id))
        bump_version(user_id, conn)
    clear_retrieval_cache(user_id)
    return {
        "id": recycle_id, "kind": kind, "ref_id": ref_id, "label": label,
        "deleted_at": deleted, "purge_after": purge,
    }


def _recycle_payload(user_id: str, ref_id: str, kind: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT payload FROM memory_recycle WHERE user_id=? AND ref_id=? AND kind=? "
            "ORDER BY deleted_at DESC LIMIT 1", (user_id, ref_id, kind)
        ).fetchone()
    return json.loads(row["payload"]) if row else None


def _recycle(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    item["days_remaining"] = max(0, clock.days_between(now_iso(), item["purge_after"]))
    return item


def list_recycle(user_id: str) -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            "SELECT id,user_id,kind,ref_id,label,deleted_at,purge_after FROM memory_recycle "
            "WHERE user_id=? ORDER BY deleted_at DESC", (user_id,)
        ).fetchall()
    return [_recycle(r) for r in rows]


def get_recycle(user_id: str, recycle_id: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM memory_recycle WHERE id=? AND user_id=?", (recycle_id, user_id)
        ).fetchone()
    return _recycle(row) if row else None


def restore_memory(
    user_id: str, recycle_id: str, authorization_id: str | None = None
) -> tuple[str, dict[str, Any] | None]:
    """返回 (state, item)。授权复核不通过时返回 authorization_required。"""
    item = get_recycle(user_id, recycle_id)
    if not item:
        return "not_found", None
    if item["days_remaining"] <= 0:
        return "expired", item
    with db() as conn:
        row = conn.execute(
            "SELECT payload FROM memory_recycle WHERE id=? AND user_id=?", (recycle_id, user_id)
        ).fetchone()
    payload = json.loads(row["payload"])

    needs_auth = item["kind"] == "summary" or (
        item["kind"] == "diary" and bool(payload.get("use_in_chat"))
    )
    if needs_auth:
        auth = None
        if authorization_id:
            candidate = get_authorization(user_id, authorization_id)
            if candidate and candidate["status"] == "active":
                auth = candidate
        if not auth:
            return "authorization_required", item
        if auth.get("summary_id") not in (None, item["ref_id"]):
            return "authorization_required", item

    with db() as conn:
        if item["kind"] == "diary":
            conn.execute(
                "INSERT INTO diaries "
                "(id,user_id,kind,origin,role,title,body,day,status,readonly,use_in_chat,archive_tag,is_example,created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    payload["id"], user_id, payload["kind"], payload["origin"], payload.get("role"),
                    payload["title"], payload["body"], payload["day"], payload["status"],
                    int(payload["readonly"]), int(payload["use_in_chat"]), payload.get("archive_tag"),
                    int(payload.get("is_example", False)), now_iso(),
                ),
            )
        elif item["kind"] == "summary":
            conn.execute(
                "UPDATE shared_summaries SET revoked=0 WHERE id=? AND user_id=?",
                (item["ref_id"], user_id),
            )
        elif item["kind"] == "chat":
            for msg in payload.get("items", []):
                conn.execute(
                    "INSERT OR REPLACE INTO messages (id,user_id,mode,speaker,text,created_at,mood,topic_id) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (
                        msg["id"], user_id, item["ref_id"], msg["speaker"], msg["text"],
                        msg["created_at"], msg.get("mood", "neutral"), msg.get("topic_id"),
                    ),
                )
        conn.execute("DELETE FROM memory_recycle WHERE id=? AND user_id=?", (recycle_id, user_id))
        bump_version(user_id, conn)
    clear_retrieval_cache(user_id)
    return "restored", {**item, "restored_at": now_iso()}


def purge_expired_memory(user_id: str | None = None) -> int:
    sql = "DELETE FROM memory_recycle WHERE purge_after<=?"
    params: list[Any] = [now_iso()]
    if user_id:
        sql += " AND user_id=?"
        params.append(user_id)
    with db() as conn:
        cursor = conn.execute(sql, params)
        return cursor.rowcount


# ---------- 第六轮：断点人生书（归属绑定 user_id+role，只下发逐龄摘要） ----------

def _book_job(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    d = dict(row)
    d["chapters"] = json.loads(d.pop("chapters_summary", "[]") or "[]")
    return d


def get_book_job(user_id: str, role: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM lifecycle_books WHERE user_id=? AND role=?", (user_id, role)
        ).fetchone()
    return _book_job(row) if row else None


def upsert_book_job(
    user_id: str,
    role: str,
    *,
    book_id: str,
    status: str,
    next_age: int,
    total_chars: int,
    target_chars: int,
    max_age: int,
    chapters: list[dict[str, Any]],
    fingerprint: str,
    model_version: str | None,
    provider: str | None,
    verified_date: str | None,
) -> dict[str, Any]:
    """创建或按幂等指纹更新断点人生书任务；归属始终为 token 所属账户。"""
    brief = [
        {
            "age": int(c.get("age", 0)),
            "title": str(c.get("title", "")),
            "summary": str(c.get("summary", "")),
            "status": str(c.get("status", "pending")),
            "chars": int(c.get("chars", 0)),
        }
        for c in chapters
    ]
    created = now_iso()
    with db() as conn:
        conn.execute(
            "INSERT INTO lifecycle_books "
            "(user_id,role,book_id,status,next_age,total_chars,target_chars,max_age,chapters_summary,"
            "owner_user_id,model_version,provider,verified_date,request_fingerprint,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(user_id,role) DO UPDATE SET "
            "book_id=excluded.book_id, status=excluded.status, next_age=excluded.next_age, "
            "total_chars=excluded.total_chars, target_chars=excluded.target_chars, max_age=excluded.max_age, "
            "chapters_summary=excluded.chapters_summary, model_version=excluded.model_version, "
            "provider=excluded.provider, verified_date=excluded.verified_date, "
            "request_fingerprint=excluded.request_fingerprint, updated_at=excluded.updated_at",
            (
                user_id, role, book_id, status, next_age, total_chars, target_chars, max_age,
                json.dumps(brief, ensure_ascii=False), user_id, model_version, provider,
                verified_date, fingerprint, created, created,
            ),
        )
        conn.execute(
            "UPDATE companions SET book_status=? WHERE user_id=? AND role=?",
            ("ready" if status == "ready" else "generating", user_id, role),
        )
        bump_version(user_id, conn)
    return get_book_job(user_id, role)  # type: ignore[return-value]


def book_job_progress(user_id: str, role: str) -> int:
    job = get_book_job(user_id, role)
    if not job or not job.get("target_chars"):
        return 0
    return max(0, min(100, int(round(job.get("total_chars", 0) / job["target_chars"] * 100))))


# ---------- 第六轮：语音转写草稿（确认后才进入聊天） ----------

def create_voice_transcript(
    user_id: str, role: str, text: str, mode_used: str, draft: bool = True
) -> dict[str, Any]:
    transcript_id = new_id("trs")
    with db() as conn:
        conn.execute(
            "INSERT INTO voice_transcripts "
            "(id,user_id,role,text,mode_used,draft,confirmed,created_at) "
            "VALUES (?,?,?,?,?,?,0,?)",
            (transcript_id, user_id, role, text, mode_used, int(draft), now_iso()),
        )
    return get_voice_transcript(user_id, transcript_id)  # type: ignore[return-value]


def get_voice_transcript(user_id: str, transcript_id: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM voice_transcripts WHERE id=? AND user_id=?", (transcript_id, user_id)
        ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["draft"] = bool(d["draft"])
    d["confirmed"] = bool(d["confirmed"])
    return d


def mark_transcript_confirmed(
    user_id: str, transcript_id: str, mode: str, edited_text: str | None = None
) -> dict[str, Any] | None:
    """确认转写草稿。仅在 confirmed=0 时写入，保证并发下只确认一次；同时保存用户修订稿。"""
    with db() as conn:
        conn.execute(
            "UPDATE voice_transcripts SET confirmed=1, confirmed_mode=?, confirmed_at=?, edited_text=? "
            "WHERE id=? AND user_id=? AND confirmed=0",
            (mode, now_iso(), edited_text, transcript_id, user_id),
        )
    return get_voice_transcript(user_id, transcript_id)


def confirmed_edited_text(transcript: dict[str, Any]) -> str:
    """确认后的最终文本：用户修订稿优先，未编辑时用原始转写。"""
    edited = transcript.get("edited_text")
    return (edited if isinstance(edited, str) and edited.strip() else str(transcript.get("text") or "")).strip()


# ---------- 第六轮：话题主题与来源故障 ----------

def topic_expired(published_at: str | None, days: int = 90) -> bool:
    if not published_at:
        return False
    try:
        published = date.fromisoformat(published_at[:10])
    except ValueError:
        return False
    return (clock.local_date("Asia/Shanghai") - published).days > days


def list_topics_enriched(
    user_id: str,
    interest: str | None = None,
    role: str | None = None,
) -> list[dict[str, Any]]:
    """按兴趣/角色关键词排序，过滤不感兴趣，标注过期与来源故障。"""
    items = list_topics(user_id)
    role_keywords: list[str] = []
    if role:
        companion = get_companion(user_id, role)
        role_keywords = companion.get("keywords", []) if companion else []
    scored: list[tuple[float, dict[str, Any]]] = []
    for item in items:
        freshness = "expired" if topic_expired(item.get("published_at")) else "fresh"
        status = item.get("source_status") or "ok"
        # 演示条目没有可访问原链接时标为来源不可用（可验证新闻需要渠道）。
        if not item.get("demo") and not item.get("url"):
            status = "unavailable"
        item["freshness"] = freshness
        item["source_status"] = status
        haystack = " ".join(str(item.get(k, "")) for k in ("title", "summary", "topic", "source_name"))
        score = 0.0
        if interest and interest.strip() and interest.strip() in haystack:
            score += 3.0
        for keyword in role_keywords:
            if keyword and keyword in haystack:
                score += 1.0
        if freshness == "expired":
            score -= 5.0
        if status == "unavailable":
            score -= 5.0
        scored.append((score, item))
    scored.sort(key=lambda pair: (-pair[0], pair[1].get("published_at") or ""))
    # 来源故障与过期保留在结果中但排末尾并带明确标记，便于前端解释，不做静默丢弃。
    return [item for _, item in scored]


def add_topic_enriched(
    topic_id: str,
    title: str,
    summary: str,
    source: str,
    source_name: str,
    url: str | None,
    published_at: str | None,
    demo: bool,
    topic: str | None = None,
    source_status: str = "ok",
    reason: str | None = None,
    external_id: str | None = None,
    fetched_at: str | None = None,
) -> dict[str, Any]:
    added = add_topic(
        topic_id, title, summary, source, source_name, url, published_at, demo,
        reason=reason, external_id=external_id, fetched_at=fetched_at,
    )
    with db() as conn:
        conn.execute(
            "UPDATE topics SET topic=?, source_status=? WHERE id=?",
            (topic, source_status, added["id"]),
        )
    return {
        **added,
        "topic": topic,
        "source_status": source_status,
        "freshness": "expired" if published_at and topic_expired(published_at) else "fresh",
    }


def get_topic_settings(user_id: str) -> dict[str, Any]:
    with db() as conn:
        row = conn.execute(
            "SELECT external_requests_enabled, reason FROM topic_settings WHERE user_id=?",
            (user_id,),
        ).fetchone()
    if not row:
        return {"external_requests_enabled": True, "reason": None}
    return {
        "external_requests_enabled": bool(row["external_requests_enabled"]),
        "reason": row["reason"],
    }


def set_topic_settings(user_id: str, enabled: bool, reason: str | None = None) -> dict[str, Any]:
    with db() as conn:
        conn.execute(
            "INSERT INTO topic_settings (user_id,external_requests_enabled,reason) VALUES (?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET external_requests_enabled=excluded.external_requests_enabled, "
            "reason=excluded.reason",
            (user_id, int(enabled), reason),
        )
    return {"external_requests_enabled": enabled, "reason": reason}


def toggle_topic_interest(user_id: str, topic_id: str) -> bool:
    """切换感兴趣状态：返回切换后是否感兴趣。"""
    with db() as conn:
        row = conn.execute(
            "SELECT feedback FROM topic_feedback WHERE user_id=? AND topic_id=?",
            (user_id, topic_id),
        ).fetchone()
        interested = bool(row and row["feedback"] == "not_interested")
        if interested:
            conn.execute(
                "DELETE FROM topic_feedback WHERE user_id=? AND topic_id=?", (user_id, topic_id)
            )
        else:
            mark_topic_feedback(user_id, topic_id, "not_interested")
    return interested


# ---------- 第六轮：小家旁观气泡与情绪数据 ----------

def watch_room_state(user_id: str) -> dict[str, Any]:
    """最近一轮旁观消息作气泡；情绪标签只取消息自带的虚构 mood，basis 明确为 fictional。"""
    messages = list_messages(user_id, "watch")[-6:]
    bubbles = [
        {
            "role": m["speaker"],
            "text": m["text"],
            "mood": m.get("mood") or "neutral",
        }
        for m in messages
        if m["speaker"] in ("physical", "psychological")
    ]
    tags = [
        {"role": b["role"], "mood": b["mood"], "basis": "fictional", "source": "watch_bubble"}
        for b in bubbles
    ]
    if not tags:
        tags = [{"role": "room", "mood": "neutral", "basis": "none", "source": "no_record"}]
    room = get_room(user_id)
    return {
        "bubbles": bubbles,
        "mood_tags": tags,
        "physical_outfit": room.get("physical_outfit", ""),
        "psychological_outfit": room.get("psychological_outfit", ""),
    }
