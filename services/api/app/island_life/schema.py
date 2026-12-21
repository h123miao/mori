"""R12-01 人生书与记忆：数据库表结构（表名统一 r12_life_ 前缀）。

设计要点：
- 共享基础书（r12_life_source_book / r12_life_source_segment）只读，导入自附件原稿；
  所有账号共用同一份，任何用户修改只落在自己的副本上。
- 用户副本（r12_life_user_copy）只保存对白名单字段的 overrides，不复制正文。
- 记忆（r12_life_memory）按 (user_id, world_id, branch_id, resident_id) 严格隔离；
  以 event_id 归属，来源撤回后不再召回，恢复只出现一次。
- 删除进入 30 天回收站：deleted=1 立即停止模型调用；purge_after 过期不可恢复。
- 公共节点（r12_life_public_node）与私有书 ready 状态分开，可由附件单独读取。
- 冲突清单（r12_life_conflict）如实记录年龄/年份/地名/角色名冲突，不自行拼接。
"""
from __future__ import annotations

from .. import store

SCHEMA = """
CREATE TABLE IF NOT EXISTS r12_life_source_book (
    resident_id   TEXT NOT NULL,
    revision      TEXT NOT NULL,
    name          TEXT NOT NULL,
    source_file   TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    version       TEXT NOT NULL,
    han_count     INTEGER NOT NULL,
    imported_at   TEXT NOT NULL,
    PRIMARY KEY (resident_id, revision)
);

CREATE TABLE IF NOT EXISTS r12_life_source_segment (
    segment_id    TEXT PRIMARY KEY,
    resident_id   TEXT NOT NULL,
    revision      TEXT NOT NULL,
    category      TEXT NOT NULL,   -- basic / pre_enroll / post_move_in / inner / conditional
    seq           INTEGER NOT NULL,
    stage         TEXT,            -- 如 4岁 / 高三 / 大一
    age           INTEGER,         -- 可解析的年龄，否则 NULL
    title         TEXT,
    text          TEXT NOT NULL,
    importance    REAL NOT NULL DEFAULT 0.5,
    source_id     TEXT NOT NULL,   -- 稳定来源标识，供按来源撤回
    created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_r12seg_res ON r12_life_source_segment(resident_id, revision, seq);
CREATE INDEX IF NOT EXISTS idx_r12seg_src ON r12_life_source_segment(source_id);

CREATE TABLE IF NOT EXISTS r12_life_public_node (
    resident_id TEXT NOT NULL,
    revision    TEXT NOT NULL,
    seq         INTEGER NOT NULL,
    stage       TEXT NOT NULL,
    text        TEXT NOT NULL,
    PRIMARY KEY (resident_id, revision, seq)
);

CREATE TABLE IF NOT EXISTS r12_life_user_copy (
    user_id     TEXT NOT NULL,
    world_id    TEXT NOT NULL,
    resident_id TEXT NOT NULL,
    revision    TEXT NOT NULL,
    overrides   TEXT NOT NULL DEFAULT '{}',
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (user_id, world_id, resident_id)
);

CREATE TABLE IF NOT EXISTS r12_life_memory (
    memory_id      TEXT PRIMARY KEY,
    user_id        TEXT NOT NULL,
    world_id       TEXT NOT NULL,
    branch_id      TEXT NOT NULL,
    resident_id    TEXT NOT NULL,
    event_id       TEXT NOT NULL,
    summary        TEXT NOT NULL,
    importance     REAL NOT NULL DEFAULT 0.5,
    occurred_at    TEXT,            -- 带 +08:00 的北京时间；NULL 表示无明确时点（基础设定）
    source_ids     TEXT NOT NULL DEFAULT '[]',
    mention_count  INTEGER NOT NULL DEFAULT 1,
    emotional      INTEGER NOT NULL DEFAULT 0,
    pinned         INTEGER NOT NULL DEFAULT 0,
    deleted        INTEGER NOT NULL DEFAULT 0,
    purge_after    TEXT,
    created_at     TEXT NOT NULL,
    UNIQUE (user_id, world_id, branch_id, resident_id, event_id)
);
CREATE INDEX IF NOT EXISTS idx_r12mem_scope ON r12_life_memory(user_id, world_id, branch_id, resident_id, deleted);
CREATE INDEX IF NOT EXISTS idx_r12mem_event ON r12_life_memory(event_id);

CREATE TABLE IF NOT EXISTS r12_life_conflict (
    conflict_id TEXT PRIMARY KEY,
    resident_id TEXT NOT NULL,
    kind        TEXT NOT NULL,   -- age / year / place / name
    detail      TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
"""

# 回收站保留天数
RECYCLE_DAYS = 30

# 记忆分类（严格按事件先后形成；入住后片段默认封存为候选，不在新世界默认发生）
CATEGORIES = ("basic", "pre_enroll", "post_move_in", "inner", "conditional")


def initialize() -> None:
    """幂等建表；由调用方（导入工具 / 应用启动）显式调用。"""
    with store.db() as conn:
        conn.executescript(SCHEMA)


def reset_all() -> None:
    """仅供测试与导入工具重建：删除本模块全部表（不影响其他组表）。"""
    with store.db() as conn:
        for t in (
            "r12_life_memory", "r12_life_user_copy", "r12_life_public_node",
            "r12_life_source_segment", "r12_life_source_book", "r12_life_conflict",
        ):
            conn.execute(f"DROP TABLE IF EXISTS {t}")
        conn.executescript(SCHEMA)
