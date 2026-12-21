"""R12-01 第一组测试：人生书导入 + facade 四接口 + 隔离/衰减/回收站。

全部使用隔离测试库与合成样本；不写真实原稿、真实数据库或完整记忆到交付包。
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from app import store
from app.island_life import facade, importer, schema, store_life

CST = "+08:00"


@pytest.fixture()
def db(tmp_path, monkeypatch):
    p = tmp_path / "life.sqlite3"
    monkeypatch.setenv("MORI_DB_PATH", str(p))
    store.init_db()
    schema.reset_all()
    return str(p)


def _scope(uid="u1", wid="w1", bid="live", rid="01"):
    return {"user_id": uid, "world_id": wid, "branch_id": bid, "resident_id": rid}


def _make_corpus(tmp_path: Path, n: int = 3):
    """构造合成原稿与 manifest/节点样本（小体量、可复现）。"""
    src = tmp_path / "src"
    src.mkdir()
    manifest = []
    nodes = []
    names = ["橘跳", "布丁", "云朵"]
    for i in range(n):
        rid = f"{i+1:02d}"
        name = names[i] if i < len(names) else f"居民{i}"
        text = (
            f"# {name} · 人生书\n\n"
            "## 一、档案卡\n| 项目 | 内容 |\n基础设定文字。\n\n"
            "## 四、年表\n### 4岁\n在院子里发现第一株花。\n### 18岁\n带着行李上岛。\n\n"
            "## 八、没说出口的\n内心深处的记忆。\n\n"
            "## 九、想过但没走的路\n另一条可能性。\n\n"
            "## 十、开学后普通的一天\n入学后遇见了别的居民。\n"
        )
        fn = f"{rid} {name}.md"
        raw = text.encode("utf-8")
        (src / fn).write_bytes(raw)  # 用 bytes 写入，避免 Windows 换行转换导致 SHA 不符
        manifest.append({
            "id": rid, "name": name, "source": fn,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "han": importer.count_han(text), "dorm": "测试",
        })
        nodes.append({"id": rid, "name": name, "nodes": [
            {"stage": "4岁", "text": "在院子里发现第一株花。"},
            {"stage": "18岁", "text": "带着行李上岛。"},
        ]})
    mf = tmp_path / "manifest.json"
    nf = tmp_path / "nodes.json"
    mf.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    nf.write_text(json.dumps(nodes, ensure_ascii=False), encoding="utf-8")
    return mf, src, nf


# ---------------- 导入测试 ----------------
def test_import_all_and_verify(db, tmp_path):
    mf, src, nf = _make_corpus(tmp_path, 3)
    res = importer.import_all(manifest_path=mf, src_dir=src, nodes_path=nf, revision="v1")
    assert res["ok"] is True and res["books"] == 3
    assert res["public_nodes"] == 6
    assert res["total_han"] > 0
    assert res["segments"] > 0
    # 分类分段
    with store.db() as conn:
        cats = {r["category"] for r in conn.execute("SELECT DISTINCT category FROM r12_life_source_segment")}
    assert {"basic", "pre_enroll", "post_move_in", "inner", "conditional"} <= cats


def test_duplicate_import_no_duplicate(db, tmp_path):
    mf, src, nf = _make_corpus(tmp_path, 2)
    r1 = importer.import_all(manifest_path=mf, src_dir=src, nodes_path=nf, revision="v1")
    with store.db() as conn:
        c1 = conn.execute("SELECT COUNT(*) c FROM r12_life_source_segment").fetchone()["c"]
    r2 = importer.import_all(manifest_path=mf, src_dir=src, nodes_path=nf, revision="v1")
    with store.db() as conn:
        c2 = conn.execute("SELECT COUNT(*) c FROM r12_life_source_segment").fetchone()["c"]
    assert c1 == c2 and r1["segments"] == r2["segments"]


def test_bad_sha_verify_fails_and_rollback(db, tmp_path):
    mf, src, nf = _make_corpus(tmp_path, 2)
    # 篡改一个原稿，使 SHA 不符
    first = json.loads(mf.read_text(encoding="utf-8"))[0]
    (src / first["source"]).write_text("被篡改的内容", encoding="utf-8")
    ok, report = importer.verify_manifest(mf, src)
    assert ok is False
    res = importer.import_all(manifest_path=mf, src_dir=src, nodes_path=nf, revision="v1")
    assert res["ok"] is False and res["error"] == "manifest_verification_failed"
    with store.db() as conn:
        assert conn.execute("SELECT COUNT(*) c FROM r12_life_source_book").fetchone()["c"] == 0


def test_import_failure_rolls_back(db, tmp_path):
    """错误摘要导致单本写入失败时，此前已写的书整体回滚。"""
    mf, src, nf = _make_corpus(tmp_path, 3)
    manifest = json.loads(mf.read_text(encoding="utf-8"))
    # 让第三本 source 指向不存在文件之外：破坏 nodes JSON 结构触发异常
    nodes = json.loads(nf.read_text(encoding="utf-8"))
    nodes[2]["nodes"] = "bad-type"  # 导入时 node.get("nodes", []) 返回 str -> 迭代出错
    nf.write_text(json.dumps(nodes, ensure_ascii=False), encoding="utf-8")
    res = importer.import_all(manifest_path=mf, src_dir=src, nodes_path=nf, revision="v1")
    assert res["ok"] is False and res["error"] == "import_failed"
    with store.db() as conn:
        assert conn.execute("SELECT COUNT(*) c FROM r12_life_source_book").fetchone()["c"] == 0


# ---------------- facade bootstrap ----------------
def test_bootstrap_profile_whitelist_and_override(db):
    res = facade.bootstrap({**_scope(), "overrides": {"major": "自定义专业"}})
    assert res["ok"] is True
    d = res["data"]
    assert d["profile"]["id"] == "01"
    assert d["profile"]["major"] == "自定义专业"
    assert "text" not in d["profile"]  # 白名单，不含正文
    assert d["ready"] is False  # 未导入


def test_bootstrap_ready_after_import(db, tmp_path):
    mf, src, nf = _make_corpus(tmp_path, 1)
    importer.import_all(manifest_path=mf, src_dir=src, nodes_path=nf, revision="v1")
    res = facade.bootstrap(_scope(rid="01"))
    assert res["ok"] and res["data"]["ready"] is True
    assert res["data"]["revision"] == "v1"
    assert res["data"]["public_node_count"] == 2


def test_resident_roster_and_regions(db):
    roster = facade.resident_roster()
    assert roster["count"] == 16
    regions = facade.residents_by_region()
    assert set(regions["regions"].keys()) == {"晴芽原野", "松果森林", "泡泡水湾", "星眠山谷"}


def test_init_status(db, tmp_path):
    s = facade.init_status()
    assert s["ready"] is False and len(s["missing_residents"]) == 16
    mf, src, nf = _make_corpus(tmp_path, 3)
    importer.import_all(manifest_path=mf, src_dir=src, nodes_path=nf, revision="v1")
    s = facade.init_status()
    assert s["imported_books"] == 3 and len(s["missing_residents"]) == 13


def test_import_diff_preview(db):
    res = facade.import_diff_preview({**_scope(), "overrides": {"major": "新专业"}})
    assert res["ok"] and res["data"]["changes"]
    assert res["data"]["changes"][0]["field"] == "major"


# ---------------- remember / recall ----------------
def test_remember_idempotent_and_event_id_ownership(db):
    base = _scope()
    r1 = facade.remember({**base, "event_id": "e1", "summary": "第一次见面", "importance": 0.8,
                          "source_ids": ["src-a"], "at": "2026-01-01T09:00:00" + CST})
    r2 = facade.remember({**base, "event_id": "e1", "summary": "第一次见面", "importance": 0.8,
                          "source_ids": ["src-a"], "at": "2026-01-01T09:00:00" + CST})
    assert r1["ok"] and r1["data"]["created"] is True
    assert r2["ok"] and r2["data"]["created"] is False
    assert r1["data"]["memory_id"] == r2["data"]["memory_id"]
    assert store_life.count_memories(user_id="u1", world_id="w1", branch_id="live", resident_id="01") == 1


def test_recall_no_future_knowledge(db):
    base = _scope()
    facade.remember({**base, "event_id": "past", "summary": "去年见过", "importance": 0.7,
                     "source_ids": [], "at": "2025-01-01T09:00:00" + CST})
    facade.remember({**base, "event_id": "future", "summary": "未来的约定", "importance": 1.0,
                     "source_ids": [], "at": "2030-01-01T09:00:00" + CST})
    res = facade.recall({**base, "at": "2026-06-01T12:00:00" + CST})
    assert res["ok"]
    ids = [m["source_event_id"] for m in res["data"]["memories"]]
    assert "past" in ids and "future" not in ids


def test_recall_minimal_fields(db):
    base = _scope()
    facade.remember({**base, "event_id": "e1", "summary": "摘要", "importance": 0.9,
                     "source_ids": [], "at": "2026-01-01T09:00:00" + CST})
    res = facade.recall(base)
    m = res["data"]["memories"][0]
    assert set(m.keys()) == {"id", "summary", "occurred_at", "source_event_id"}
    assert "正文" not in m["summary"]


def test_recall_decay_and_reinforcement(db):
    base = _scope()
    facade.remember({**base, "event_id": "old", "summary": "很久以前", "importance": 0.5,
                     "source_ids": [], "at": "2020-01-01T09:00:00" + CST})
    facade.remember({**base, "event_id": "recent", "summary": "最近", "importance": 0.5,
                     "source_ids": [], "at": "2026-06-01T09:00:00" + CST})
    res = facade.recall({**base, "at": "2026-06-02T09:00:00" + CST})
    ids = [m["source_event_id"] for m in res["data"]["memories"]]
    assert ids.index("recent") < ids.index("old")  # 近期优先


def test_recall_ceiling_eight(db):
    base = _scope()
    for i in range(12):
        facade.remember({**base, "event_id": f"e{i}", "summary": f"事件{i}", "importance": 0.5,
                         "source_ids": [], "at": "2026-01-01T09:00:00" + CST})
    assert facade.recall({**base, "limit": 99})["data"]["count"] == 8


# ---------------- 隔离 ----------------
def test_cross_account_isolation(db):
    a = _scope(uid="u1")
    b = _scope(uid="u2")
    facade.remember({**a, "event_id": "e1", "summary": "用户1的记忆", "importance": 0.9,
                     "source_ids": []})
    assert facade.recall(a)["data"]["count"] == 1
    assert facade.recall(b)["data"]["count"] == 0


def test_cross_branch_isolation(db):
    live = _scope(bid="live")
    sim = _scope(bid="sim-123")
    facade.remember({**live, "event_id": "e1", "summary": "现实分支", "importance": 0.9,
                     "source_ids": []})
    assert facade.recall(live)["data"]["count"] == 1
    assert facade.recall(sim)["data"]["count"] == 0


def test_cross_resident_isolation(db):
    r1 = _scope(rid="01")
    r2 = _scope(rid="06")
    facade.remember({**r1, "event_id": "e1", "summary": "橘跳的记忆", "importance": 0.9,
                     "source_ids": []})
    assert facade.recall(r1)["data"]["count"] == 1
    assert facade.recall(r2)["data"]["count"] == 0


# ---------------- 回收站 ----------------
def test_forget_trash_stop_recall(db):
    base = _scope()
    facade.remember({**base, "event_id": "e1", "summary": "要删除的记忆", "importance": 0.9,
                     "source_ids": ["src-x"]})
    assert facade.recall(base)["data"]["count"] == 1
    res = facade.forget({**base, "source_id": "src-x", "action": "trash"})
    assert res["ok"] and res["data"]["affected"] == 1
    assert facade.recall(base)["data"]["count"] == 0  # 立即停止召回


def test_forget_restore_once(db):
    base = _scope()
    facade.remember({**base, "event_id": "e1", "summary": "恢复测试", "importance": 0.9,
                     "source_ids": ["src-x"]})
    facade.forget({**base, "source_id": "src-x", "action": "trash"})
    facade.forget({**base, "source_id": "src-x", "action": "restore"})
    assert facade.recall(base)["data"]["count"] == 1
    # 再次 restore 不重复（幂等）
    r = facade.forget({**base, "source_id": "src-x", "action": "restore"})
    assert r["data"]["affected"] == 0
    assert facade.recall(base)["data"]["count"] == 1


def test_forget_purge_and_expired_unrecoverable(db, monkeypatch):
    base = _scope()
    facade.remember({**base, "event_id": "e1", "summary": "清除测试", "importance": 0.9,
                     "source_ids": ["src-x"]})
    facade.forget({**base, "source_id": "src-x", "action": "trash"})
    # 手动把 purge_after 设为已过期，验证过期不可召回
    with store.db() as conn:
        conn.execute("UPDATE r12_life_memory SET purge_after='2000-01-01' WHERE event_id='e1'")
    assert facade.recall(base)["data"]["count"] == 0
    # purge 物理删除
    r = facade.forget({**base, "source_id": "src-x", "action": "purge"})
    assert r["data"]["affected"] == 1
    with store.db() as conn:
        assert conn.execute("SELECT COUNT(*) c FROM r12_life_memory").fetchone()["c"] == 0


def test_deleted_memory_not_revived_by_replay(db):
    base = _scope()
    facade.remember({**base, "event_id": "e1", "summary": "重放测试", "importance": 0.9,
                     "source_ids": ["src-x"]})
    facade.forget({**base, "source_id": "src-x", "action": "trash"})
    # 同一 event 重放不应复活
    facade.remember({**base, "event_id": "e1", "summary": "重放测试", "importance": 0.9,
                     "source_ids": ["src-x"]})
    assert facade.recall(base)["data"]["count"] == 0


def test_recycle_days_is_30():
    assert schema.RECYCLE_DAYS == 30


# ---------------- 换角/改名保留人生 ----------------
def test_rename_and_switch_companion_keeps_life(db):
    base = _scope(rid="01")
    facade.remember({**base, "event_id": "e1", "summary": "橘跳的往事", "importance": 0.9,
                     "source_ids": []})
    # 改名（override）不动记忆归属
    facade.bootstrap({**base, "overrides": {"name": "新名字"}})
    assert facade.recall(base)["data"]["count"] == 1
    # 换成另一位搭子，01 的记忆仍在
    facade.bootstrap(_scope(rid="06"))
    assert facade.recall(_scope(rid="01"))["data"]["count"] == 1
    assert facade.recall(_scope(rid="06"))["data"]["count"] == 0


# ---------------- 回执格式 ----------------
def test_facade_receipts(db):
    bad = facade.bootstrap({})
    assert bad["ok"] is False and {"code", "message", "retryable"} <= bad["error"].keys()
    good = facade.recall(_scope())
    assert good["ok"] is True and "data" in good


def test_recall_by_event_id_not_time(db):
    """记忆按 event_id 归属：不同 event 即使同时间也是不同记忆。"""
    base = _scope()
    facade.remember({**base, "event_id": "e01", "summary": "事件A", "importance": 0.9,
                     "source_ids": [], "at": "2026-01-01T09:00:00" + CST})
    facade.remember({**base, "event_id": "e02", "summary": "事件B", "importance": 0.9,
                     "source_ids": [], "at": "2026-01-01T09:00:00" + CST})
    res = facade.recall(base)
    assert {m["source_event_id"] for m in res["data"]["memories"]} == {"e01", "e02"}
