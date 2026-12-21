"""第 12 轮第三组的持久化层。

约定：新表统一 r12_world_ 前缀；幂等迁移、备份和回滚；与旧岛 island_days /
island_facts 完全隔离，新旧调度器不对同一世界重复记账。
所有写入以 world_id（由认证账号派生）+ branch_id + request_id 为幂等边界。
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator

from .. import store as base_store
from . import config as cfg

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS r12_world_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- 服务端实际权限：仅改 view 查询参数不能提权。
CREATE TABLE IF NOT EXISTS r12_world_permissions (
    world_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    view TEXT NOT NULL,
    granted_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (world_id, user_id, view)
);

CREATE TABLE IF NOT EXISTS r12_world_residents (
    world_id TEXT NOT NULL,
    resident_id TEXT NOT NULL,
    role TEXT NOT NULL,
    home_place TEXT NOT NULL DEFAULT '',
    nickname TEXT,
    initialized_at TEXT,
    PRIMARY KEY (world_id, resident_id)
);

-- 地点可配置：开放时间与出行耗时。
CREATE TABLE IF NOT EXISTS r12_world_places (
    world_id TEXT NOT NULL,
    place_id TEXT NOT NULL,
    name TEXT NOT NULL,
    region TEXT NOT NULL,
    open_at TEXT NOT NULL,
    close_at TEXT NOT NULL,
    travel_minutes INTEGER NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (world_id, place_id)
);

-- 唯一事件：参与者、当时坐标、知情范围、公开气泡、时间、来源一次落库。
-- UNIQUE(world_id,branch_id,request_id) 保证重试/并发不重复记账。
CREATE TABLE IF NOT EXISTS r12_world_events (
    event_id TEXT PRIMARY KEY,
    world_id TEXT NOT NULL,
    branch_id TEXT NOT NULL,
    day TEXT NOT NULL,
    at TEXT NOT NULL,
    region INTEGER NOT NULL,
    place TEXT NOT NULL,
    actors TEXT NOT NULL,
    title TEXT NOT NULL,
    visibility TEXT NOT NULL,
    lines TEXT NOT NULL DEFAULT '[]',
    positions TEXT NOT NULL DEFAULT '{}',
    known_to TEXT NOT NULL DEFAULT '[]',
    public_bubble TEXT,
    request_id TEXT NOT NULL,
    source TEXT NOT NULL,
    counts_to_quota INTEGER NOT NULL DEFAULT 1,
    mode_used TEXT NOT NULL DEFAULT 'local',
    created_at TEXT NOT NULL,
    UNIQUE (world_id, branch_id, request_id)
);
CREATE INDEX IF NOT EXISTS idx_r12w_events_scope ON r12_world_events(world_id,branch_id,day,at);

-- 每名参与者独立一份可展示日记；重试幂等。
CREATE TABLE IF NOT EXISTS r12_world_diaries (
    world_id TEXT NOT NULL,
    branch_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    resident_id TEXT NOT NULL,
    at TEXT NOT NULL,
    excerpt TEXT NOT NULL,
    mode_used TEXT NOT NULL DEFAULT 'local',
    PRIMARY KEY (world_id, branch_id, event_id, resident_id)
);

CREATE TABLE IF NOT EXISTS r12_world_relationships (
    world_id TEXT NOT NULL,
    branch_id TEXT NOT NULL,
    from_id TEXT NOT NULL,
    to_id TEXT NOT NULL,
    trust REAL NOT NULL DEFAULT 0,
    closeness REAL NOT NULL DEFAULT 0,
    caution REAL NOT NULL DEFAULT 0,
    nickname TEXT NOT NULL DEFAULT '',
    evidence_ids TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (world_id, branch_id, from_id, to_id)
);

-- 预算同时限制实际 Token、调用次数及费用。
CREATE TABLE IF NOT EXISTS r12_world_quota (
    world_id TEXT NOT NULL,
    branch_id TEXT NOT NULL,
    day TEXT NOT NULL,
    used INTEGER NOT NULL DEFAULT 0,
    event_limit INTEGER NOT NULL DEFAULT 32,
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    calls INTEGER NOT NULL DEFAULT 0,
    estimated_cny REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (world_id, branch_id, day)
);

-- 幂等发件箱：写入实际完成事件后派发记忆/反思写入，失败可恢复。
CREATE TABLE IF NOT EXISTS r12_world_outbox (
    request_id TEXT PRIMARY KEY,
    world_id TEXT NOT NULL,
    branch_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    error_code TEXT,
    created_at TEXT NOT NULL
);

-- 模拟分支：7/30/365 天独立存储，可暂停/恢复/清理，正式岛状态不变。
CREATE INDEX IF NOT EXISTS world_pending ON r12_world_outbox(status, created_at);
CREATE TABLE IF NOT EXISTS r12_world_simulations (
    id TEXT PRIMARY KEY,
    world_id TEXT NOT NULL,
    branch_id TEXT NOT NULL UNIQUE,
    days INTEGER NOT NULL,
    status TEXT NOT NULL,
    completed_days INTEGER NOT NULL DEFAULT 0,
    event_count INTEGER NOT NULL DEFAULT 0,
    quota TEXT NOT NULL DEFAULT '{}',
    mode_used TEXT NOT NULL DEFAULT 'local',
    token_limit INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS r12_world_locations (
    world_id TEXT NOT NULL,
    branch_id TEXT NOT NULL,
    day TEXT NOT NULL,
    at TEXT NOT NULL,
    resident_id TEXT NOT NULL,
    place TEXT NOT NULL,
    PRIMARY KEY (world_id, branch_id, day, at, resident_id)
);
"""

TABLES = (
    "r12_world_meta", "r12_world_permissions", "r12_world_residents", "r12_world_places",
    "r12_world_events", "r12_world_diaries", "r12_world_relationships", "r12_world_quota",
    "r12_world_outbox", "r12_world_simulations", "r12_world_locations",
)


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    with base_store.db() as conn:
        yield conn


def _meta_get(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM r12_world_meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def _backup(conn: sqlite3.Connection, version: int) -> str:
    tag = f"r12w_bak_v{version}"
    for table in TABLES:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if not exists:
            continue
        conn.execute(f"DROP TABLE IF EXISTS {tag}_{table}")
        conn.execute(f"CREATE TABLE {tag}_{table} AS SELECT * FROM {table}")
    conn.execute(
        "INSERT OR REPLACE INTO r12_world_meta(key,value) VALUES(?,?)",
        (f"backup_v{version}", tag),
    )
    return tag


def initialize() -> dict[str, Any]:
    """幂等迁移：版本一致时不动数据；升级前自动备份；重复调用无副作用。"""
    with db() as conn:
        conn.executescript("CREATE TABLE IF NOT EXISTS r12_world_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);")
        current = int(_meta_get(conn, "schema_version") or 0)
        backup_tag = None
        if current and current < SCHEMA_VERSION:
            backup_tag = _backup(conn, current)
        conn.executescript(SCHEMA)
        # 兼容早期库：缺列补齐（幂等）。
        _ensure_columns(conn, "r12_world_events", {
            "public_bubble": "TEXT", "counts_to_quota": "INTEGER NOT NULL DEFAULT 1",
            "mode_used": "TEXT NOT NULL DEFAULT 'local'",
        })
        conn.execute(
            "INSERT OR REPLACE INTO r12_world_meta(key,value) VALUES('schema_version',?)",
            (str(SCHEMA_VERSION),),
        )
        return {"schema_version": SCHEMA_VERSION, "previous_version": current, "backup": backup_tag,
                "idempotent": current == SCHEMA_VERSION}


def _ensure_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
    for name, ddl in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


def backup(version: int = SCHEMA_VERSION) -> str:
    with db() as conn:
        return _backup(conn, version)


def rollback(version: int = SCHEMA_VERSION) -> dict[str, Any]:
    """从 initialize 生成的备份表恢复；没有备份时明确拒绝，不静默清空。"""
    tag = f"r12w_bak_v{version}"
    with db() as conn:
        present = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (f"{tag}_r12_world_meta",)
        ).fetchone()
        if not present:
            return {"ok": False, "error": {"code": "backup_missing", "message": "没有可回滚的备份", "retryable": False}}
        restored = []
        for table in TABLES:
            src = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (f"{tag}_{table}",)
            ).fetchone()
            if not src:
                continue
            conn.execute(f"DELETE FROM {table}")
            conn.execute(f"INSERT INTO {table} SELECT * FROM {tag}_{table}")
            restored.append(table)
        return {"ok": True, "data": {"backup": tag, "restored": restored}}


# ---------------- 居民 / 地点 ----------------

def initialize_world(world_id: str, physical_id: str | None, psychological_id: str | None,
                     overrides: dict[str, Any] | None, at: str) -> dict[str, Any]:
    with db() as conn:
        for resident in cfg.RESIDENTS:
            conn.execute(
                "INSERT OR IGNORE INTO r12_world_residents(world_id,resident_id,role,home_place,initialized_at) "
                "VALUES(?,?,'resident',?,?)",
                (world_id, resident["id"], resident["home"], at),
            )
        conn.execute(
            "INSERT OR IGNORE INTO r12_world_residents(world_id,resident_id,role,home_place,initialized_at) "
            "VALUES(?,?,'user','用户住所',?)",
            (world_id, cfg.USER_RESIDENT_ID, at),
        )
        for place in cfg.DEFAULT_PLACES:
            conn.execute(
                "INSERT OR IGNORE INTO r12_world_places(world_id,place_id,name,region,open_at,close_at,travel_minutes) "
                "VALUES(?,?,?,?,?,?,?)",
                (world_id, place["id"], place["name"], place["region"],
                 place["open"], place["close"], place["travel_minutes"]),
            )
        # 允许的初始化编辑：只改公开白名单里的昵称，不动原稿节点。
        for rid, patch in (overrides or {}).get("residents", {}).items():
            if rid in cfg.BY_ID and isinstance(patch, dict) and isinstance(patch.get("nickname"), str):
                conn.execute(
                    "UPDATE r12_world_residents SET nickname=? WHERE world_id=? AND resident_id=?",
                    (patch["nickname"][:40], world_id, rid),
                )
        for pid, patch in (overrides or {}).get("places", {}).items():
            if pid in cfg.PLACE_BY_ID and isinstance(patch, dict):
                conn.execute(
                    "UPDATE r12_world_places SET enabled=?,open_at=?,close_at=?,travel_minutes=? "
                    "WHERE world_id=? AND place_id=?",
                    (1 if patch.get("enabled", True) else 0,
                     str(patch.get("open", cfg.PLACE_BY_ID[pid]["open"])),
                     str(patch.get("close", cfg.PLACE_BY_ID[pid]["close"])),
                     int(patch.get("travel_minutes", cfg.PLACE_BY_ID[pid]["travel_minutes"])),
                     world_id, pid),
                )
        conn.execute(
            "INSERT OR IGNORE INTO r12_world_meta(key,value) VALUES(?,?)",
            (f"init:{world_id}", json.dumps({"physical_id": physical_id, "psychological_id": psychological_id},
                                             ensure_ascii=False)),
        )
    return {"world_id": world_id, "residents": len(cfg.RESIDENT_IDS) + 1,
            "places": len(cfg.DEFAULT_PLACES), "physical_id": physical_id,
            "psychological_id": psychological_id}


def places(world_id: str) -> list[dict[str, Any]]:
    with db() as conn:
        return [{"id": r["place_id"], "name": r["name"], "region": r["region"],
                 "open": r["open_at"], "close": r["close_at"],
                 "travel_minutes": r["travel_minutes"], "enabled": bool(r["enabled"])}
                for r in conn.execute(
                    "SELECT place_id,name,region,open_at,close_at,travel_minutes,enabled "
                    "FROM r12_world_places WHERE world_id=? ORDER BY place_id", (world_id,))]


def world_initialized(world_id: str) -> bool:
    with db() as conn:
        return conn.execute(
            "SELECT 1 FROM r12_world_residents WHERE world_id=? LIMIT 1", (world_id,)
        ).fetchone() is not None


# ---------------- 事件 / 日记 / 关系 / 坐标 ----------------

def put_event(event: dict[str, Any]) -> tuple[bool, str]:
    """幂等写入。返回 (created, event_id)；并发/重试返回原事件，不重复记账。"""
    rid = event["request_id"]
    with db() as conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        old = conn.execute(
            "SELECT event_id FROM r12_world_events WHERE world_id=? AND branch_id=? AND request_id=?",
            (event["world_id"], event["branch_id"], rid),
        ).fetchone()
        if old:
            return False, old["event_id"]
        conn.execute(
            "INSERT INTO r12_world_events(event_id,world_id,branch_id,day,at,region,place,actors,title,"
            "visibility,lines,positions,known_to,public_bubble,request_id,source,counts_to_quota,mode_used,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (event["event_id"], event["world_id"], event["branch_id"], event["day"], event["at"],
             event["region"], event["place"], json.dumps(event["actors"], ensure_ascii=False),
             event["title"], event["visibility"], json.dumps(event.get("lines", []), ensure_ascii=False),
             json.dumps(event.get("positions", {}), ensure_ascii=False),
             json.dumps(event.get("known_to", []), ensure_ascii=False), event.get("public_bubble"),
             rid, event.get("source", "scheduler"),
             1 if event.get("counts_to_quota", True) else 0,
             event.get("mode_used", "local"), event["created_at"]),
        )
        for rid_actor, place in (event.get("positions") or {}).items():
            conn.execute(
                "INSERT OR IGNORE INTO r12_world_locations(world_id,branch_id,day,at,resident_id,place) "
                "VALUES(?,?,?,?,?,?)",
                (event["world_id"], event["branch_id"], event["day"], event["at"], rid_actor, place),
            )
        return True, event["event_id"]


def _event_out(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "event_id": row["event_id"], "world_id": row["world_id"], "branch_id": row["branch_id"],
        "day": row["day"], "at": row["at"], "region": row["region"], "place": row["place"],
        "actors": json.loads(row["actors"]), "title": row["title"],
        "visibility": row["visibility"], "lines": json.loads(row["lines"]),
        "positions": json.loads(row["positions"]), "known_to": json.loads(row["known_to"]),
        "public_bubble": row["public_bubble"], "request_id": row["request_id"],
        "source": row["source"], "counts_to_quota": bool(row["counts_to_quota"]),
        "mode_used": row["mode_used"],
    }


def events(world_id: str, branch_id: str, day: str, *, until: str | None = None) -> list[dict[str, Any]]:
    with db() as conn:
        sql = "SELECT * FROM r12_world_events WHERE world_id=? AND branch_id=? AND day=?"
        args: list[Any] = [world_id, branch_id, day]
        if until:
            sql += " AND at<=?"
            args.append(until)
        sql += " ORDER BY at,event_id"
        return [_event_out(r) for r in conn.execute(sql, args)]


def event(world_id: str, branch_id: str, event_id: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM r12_world_events WHERE world_id=? AND branch_id=? AND event_id=?",
            (world_id, branch_id, event_id),
        ).fetchone()
        return _event_out(row) if row else None


def put_diary(world_id: str, branch_id: str, event_id: str, resident_id: str,
              at: str, excerpt: str, mode_used: str = "local") -> bool:
    with db() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO r12_world_diaries(world_id,branch_id,event_id,resident_id,at,excerpt,mode_used) "
            "VALUES(?,?,?,?,?,?,?)", (world_id, branch_id, event_id, resident_id, at, excerpt[:500], mode_used),
        )
        return cur.rowcount > 0


def diary_entries(world_id: str, branch_id: str, *, event_id: str | None = None,
                   resident_id: str | None = None, day: str | None = None) -> list[dict[str, Any]]:
    with db() as conn:
        sql = ("SELECT d.event_id,d.resident_id,d.at,d.excerpt FROM r12_world_diaries d "
               "JOIN r12_world_events e ON e.event_id=d.event_id AND e.world_id=d.world_id "
               "AND e.branch_id=d.branch_id WHERE d.world_id=? AND d.branch_id=?")
        args: list[Any] = [world_id, branch_id]
        for column, value in (("d.event_id", event_id), ("d.resident_id", resident_id), ("e.day", day)):
            if value:
                sql += f" AND {column}=?"
                args.append(value)
        sql += " ORDER BY d.at,d.resident_id"
        return [{"event_id": r["event_id"], "resident_id": r["resident_id"],
                 "at": r["at"], "excerpt": r["excerpt"]}
                for r in conn.execute(sql, args)]


def put_relationship(world_id: str, branch_id: str, rel: dict[str, Any], at: str) -> None:
    with db() as conn:
        conn.execute(
            "INSERT INTO r12_world_relationships(world_id,branch_id,from_id,to_id,trust,closeness,"
            "caution,nickname,evidence_ids,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(world_id,branch_id,from_id,to_id) DO UPDATE SET trust=excluded.trust,"
            "closeness=excluded.closeness,caution=excluded.caution,nickname=excluded.nickname,"
            "evidence_ids=excluded.evidence_ids,updated_at=excluded.updated_at",
            (world_id, branch_id, rel["from_id"], rel["to_id"], float(rel.get("trust", 0)),
             float(rel.get("closeness", 0)), float(rel.get("caution", 0)),
             str(rel.get("nickname", "")), json.dumps(rel.get("evidence_ids", [])), at),
        )


def relationships(world_id: str, branch_id: str, *, day: str | None = None) -> list[dict[str, Any]]:
    with db() as conn:
        sql = "SELECT * FROM r12_world_relationships WHERE world_id=? AND branch_id=?"
        args: list[Any] = [world_id, branch_id]
        if day:
            sql += (" AND EXISTS (SELECT 1 FROM r12_world_events e WHERE e.world_id=r12_world_relationships.world_id "
                    "AND e.branch_id=r12_world_relationships.branch_id AND e.day=? "
                    "AND (e.actors LIKE '%'||r12_world_relationships.from_id||'%' "
                    "AND e.actors LIKE '%'||r12_world_relationships.to_id||'%'))")
            args.append(day)
        sql += " ORDER BY from_id,to_id"
        return [{"from_id": r["from_id"], "to_id": r["to_id"], "trust": r["trust"],
                 "closeness": r["closeness"], "caution": r["caution"], "nickname": r["nickname"],
                 "evidence_ids": json.loads(r["evidence_ids"])} for r in conn.execute(sql, args)]


def quota(world_id: str, branch_id: str, day: str) -> dict[str, Any]:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM r12_world_quota WHERE world_id=? AND branch_id=? AND day=?",
            (world_id, branch_id, day),
        ).fetchone()
        if not row:
            return {"used": 0, "limit": cfg.DAILY_EVENT_LIMIT, "tokens_in": 0, "tokens_out": 0,
                    "calls": 0, "estimated_cny": 0.0}
        return {"used": row["used"], "limit": row["event_limit"], "tokens_in": row["tokens_in"],
                "tokens_out": row["tokens_out"], "calls": row["calls"],
                "estimated_cny": round(row["estimated_cny"], 6)}


def ensure_quota(world_id: str, branch_id: str, day: str) -> None:
    with db() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO r12_world_quota(world_id,branch_id,day,event_limit) VALUES(?,?,?,?)",
            (world_id, branch_id, day, cfg.DAILY_EVENT_LIMIT),
        )


def consume_quota(world_id: str, branch_id: str, day: str, *, events: int = 1,
                  tokens_in: int = 0, tokens_out: int = 0, calls: int = 0, cost: float = 0.0) -> None:
    with db() as conn:
        ensure_quota(world_id, branch_id, day)
        conn.execute(
            "UPDATE r12_world_quota SET used=used+?,tokens_in=tokens_in+?,tokens_out=tokens_out+?,"
            "calls=calls+?,estimated_cny=estimated_cny+? WHERE world_id=? AND branch_id=? AND day=?",
            (events, tokens_in, tokens_out, calls, cost, world_id, branch_id, day),
        )


def locations(world_id: str, branch_id: str, day: str, *, until: str | None = None) -> dict[str, str]:
    with db() as conn:
        sql = ("SELECT resident_id,place,at FROM r12_world_locations "
               "WHERE world_id=? AND branch_id=? AND day=?")
        args: list[Any] = [world_id, branch_id, day]
        if until:
            sql += " AND at<=?"
            args.append(until)
        sql += " ORDER BY at,resident_id"
        out: dict[str, str] = {}
        for r in conn.execute(sql, args):
            out[r["resident_id"]] = r["place"]
        return out


# ---------------- 权限 / 发件箱 / 模拟 ----------------

def grant_view(world_id: str, user_id: str, view: str, granted_by: str, at: str) -> None:
    with db() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO r12_world_permissions(world_id,user_id,view,granted_by,created_at) "
            "VALUES(?,?,?,?,?)", (world_id, user_id, view, granted_by, at),
        )


def has_view(world_id: str, user_id: str, view: str) -> bool:
    if view == "resident":
        return True
    with db() as conn:
        return conn.execute(
            "SELECT 1 FROM r12_world_permissions WHERE world_id=? AND user_id=? AND view=?",
            (world_id, user_id, view),
        ).fetchone() is not None


def outbox_add(request_id: str, world_id: str, branch_id: str, kind: str,
               payload: dict[str, Any], at: str) -> None:
    with db() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO r12_world_outbox(request_id,world_id,branch_id,kind,payload,created_at) "
            "VALUES(?,?,?,?,?,?)",
            (request_id, world_id, branch_id, kind, json.dumps(payload, ensure_ascii=False), at),
        )


def outbox_pending(limit: int = 128) -> list[dict[str, Any]]:
    with db() as conn:
        return [{"request_id": r["request_id"], "world_id": r["world_id"],
                 "branch_id": r["branch_id"], "kind": r["kind"],
                 "payload": json.loads(r["payload"]), "attempts": r["attempts"]}
                for r in conn.execute(
                    "SELECT * FROM r12_world_outbox WHERE status='pending' ORDER BY created_at LIMIT ?",
                    (limit,))]


def outbox_done(request_id: str, status: str = "done", error_code: str | None = None) -> None:
    with db() as conn:
        conn.execute(
            "UPDATE r12_world_outbox SET status=?,attempts=attempts+1,error_code=? WHERE request_id=?",
            (status, error_code, request_id),
        )


def put_simulation(sim: dict[str, Any]) -> None:
    with db() as conn:
        conn.execute(
            "INSERT INTO r12_world_simulations(id,world_id,branch_id,days,status,completed_days,"
            "event_count,quota,mode_used,token_limit,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status,"
            "completed_days=excluded.completed_days,event_count=excluded.event_count,"
            "quota=excluded.quota,updated_at=excluded.updated_at",
            (sim["id"], sim["world_id"], sim["branch_id"], sim["days"], sim["status"],
             sim["completed_days"], sim["event_count"], json.dumps(sim.get("quota", {})),
             sim.get("mode_used", "local"), sim["token_limit"], sim["created_at"], sim["updated_at"]),
        )


def simulation(world_id: str, sim_id: str) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM r12_world_simulations WHERE world_id=? AND id=?", (world_id, sim_id)
        ).fetchone()
        if not row:
            return None
        return dict(row) | {"quota": json.loads(row["quota"])}


def simulations(world_id: str) -> list[dict[str, Any]]:
    with db() as conn:
        return [dict(r) | {"quota": json.loads(r["quota"])}
                for r in conn.execute(
                    "SELECT * FROM r12_world_simulations WHERE world_id=? ORDER BY created_at,id", (world_id,))]


def delete_branch(world_id: str, branch_id: str) -> dict[str, int]:
    """清理模拟分支：只删该 branch 的数据，正式岛 live 分支不受影响。"""
    counts: dict[str, int] = {}
    with db() as conn:
        for table, column in (("r12_life_memory", "memory_id"), ("r12_world_events", "event_id"), ("r12_world_diaries", "event_id"),
                             ("r12_world_relationships", "from_id"), ("r12_world_quota", "day"),
                             ("r12_world_locations", "resident_id"), ("r12_world_outbox", "request_id")):
            cur = conn.execute(f"DELETE FROM {table} WHERE world_id=? AND branch_id=?", (world_id, branch_id))
            counts[table] = cur.rowcount
        conn.execute("DELETE FROM r12_world_simulations WHERE world_id=? AND branch_id=?", (world_id, branch_id))
    return counts
