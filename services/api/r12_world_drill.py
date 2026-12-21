"""第 12 轮第三组 API 联调演练脚本（可直接运行）。

    cd services/api
    python r12_world_drill.py

用隔离临时库 + 局部测试替身（保留第三组的独立契约测试），跑三处页面的请求/响应/空态/权限实例、
共同合成验收用例、模拟暂停与恢复，并输出脱敏证据 r12_world_drill_evidence.json。
合成数据只进演练库，不写进新岛；不联网、不调付费模型、不发真实提醒。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
DB = Path(tempfile.mkdtemp(prefix="r12w_drill_")) / "mori.sqlite3"
os.environ["MORI_DB_PATH"] = str(DB)
os.environ["MORI_NOW"] = "2026-12-20T23:59:00+08:00"

from fastapi.testclient import TestClient  # noqa: E402
from app import store as base_store  # noqa: E402
from app.island_world import config as cfg, facades, store as ws  # noqa: E402
from app.main import app  # noqa: E402

V2 = "/v1/island/v2"
EVIDENCE: dict = {"drill": "R12-03", "mode": "simulated/local", "substitutes": [], "cases": []}


class DrillLife:
    @staticmethod
    def bootstrap(p): return {"ok": True, "data": {"profile": {"willingness": 0.9}, "revision": 1, "ready": True}}
    @staticmethod
    def recall(p): return {"ok": True, "data": {"memories": []}}
    @staticmethod
    def remember(p): return {"ok": True, "data": {"memory_id": "mem-drill", "created": True}}
    @staticmethod
    def forget(p): return {"ok": True, "data": {"affected": 0}}


class DrillMinds:
    async def decide(self, p):
        return {"action": "speak", "target_ids": [], "text": f"我（{p['resident_id']}）在这儿。",
                "usage": {"input_tokens": 10, "output_tokens": 6}, "mode_used": "local"}

    @staticmethod
    def reflect(p):
        return {"relationship": {"trust": 0.4, "closeness": 0.3, "caution": 0.1,
                                 "evidence_ids": [p["event"]["event_id"]]},
                "memory": {"summary": "一次相遇", "importance": 0.4, "source_ids": []},
                "diary_excerpt": "我今天遇见了朋友。"}


def put(event_id, day, at, region, place, actors, title, visibility, known, world_id):
    ws.put_event({"event_id": event_id, "world_id": world_id, "branch_id": "live", "day": day,
                  "at": at, "region": region, "place": place, "actors": actors, "title": title,
                  "visibility": visibility, "lines": [{"actor": actors[0], "text": "我今天…"}],
                  "positions": {a: place for a in actors}, "known_to": known,
                  "public_bubble": None, "request_id": f"drill:{event_id}", "source": "synthetic",
                  "mode_used": "local", "created_at": cfg.at_iso()})


def case(name, method, path, client, headers, body=None, expect=200):
    url = path if path.startswith("/v1/") else V2 + path
    r = client.request(method, url, headers=headers, json=body)
    payload = r.json() if r.content else {}
    EVIDENCE["cases"].append({"name": name, "method": method, "path": url, "status": r.status_code,
                              "response": json.loads(json.dumps(payload, ensure_ascii=False))})
    assert r.status_code == expect, (name, r.status_code, str(payload)[:300])
    print(f"  [{r.status_code}] {method} {path}  <- {str(payload)[:180]}")
    return payload


def main():
    base_store.init_db()
    facades.set_facades(life=DrillLife(), minds=DrillMinds(), source="r12_world_drill")
    EVIDENCE["substitutes"] = facades.probe()["substitutes"]
    with TestClient(app) as c:
        s = c.post("/v1/session", json={"display_name": "演练账号", "timezone": "Asia/Shanghai"}).json()
        h = {"Authorization": f"Bearer {s['token']}"}
        wid = cfg.world_id_of(s["user_id"])
        ws.initialize_world(wid, "06", "14", None, cfg.at_iso())
        put("e01", "2026-12-20", "2026-12-20T09:00:00+08:00", 0, "field", ["06", "01"],
            "晴芽原野的问候", "public", ["17"], wid)
        put("e02", "2026-12-20", "2026-12-20T09:00:00+08:00", 2, "pier", ["14", "15"],
            "泡泡水湾的石子", "public", ["17"], wid)
        put("e03", "2026-12-20", "2026-12-20T09:00:00+08:00", 1, "greenhouse", ["05", "13"],
            "不可见事件标题", "private", ["05", "13"], wid)
        put("e04", "2026-12-20", "2026-12-20T10:00:00+08:00", 0, "field", ["06", "01"],
            "同一对再次相遇", "public", ["17"], wid)
        for eid, rid in (("e01", "06"), ("e01", "01"), ("e04", "06"), ("e04", "01")):
            ws.put_diary(wid, "live", eid, rid, "2026-12-20T09:00:00+08:00", f"我（{rid}）在那一刻。")
        ws.put_relationship(wid, "live", {"from_id": "06", "to_id": "01", "trust": 0.5,
                            "closeness": 0.4, "caution": 0.1, "evidence_ids": ["e01", "e04"]},
                            "2026-12-20T09:00:00+08:00")

        print("\n探索 → 居民手册 / 关系 / 时光")
        case("居民手册列表", "GET", "/residents", c, h)
        case("居民手册详情", "GET", "/residents/06", c, h)
        case("关系（按日）", "GET", "/relationships?day=2026-12-20", c, h)
        case("时光预算与上限", "GET", "/simulations", c, h)
        case("未授权上帝视角被拒", "GET", "/snapshot?view=observer", c, h, expect=403)

        print("\n小家 → 全岛足迹 → 相遇的地方")
        case("新足迹相遇列表", "GET", "/encounters?day=2026-12-20", c, h)
        case("新足迹空态", "GET", "/encounters?day=2026-12-19", c, h)
        case("快照（同源事件）", "GET", "/snapshot?day=2026-12-20", c, h)
        case("事件详情含 diary_entries", "GET", "/events/e01", c, h)
        case("回放坐标", "GET", "/events/e01/replay", c, h)
        case("旧版足迹快照回归", "GET", "/v1/island?date=2026-12-20", c, h)

        print("\n日记 → 现有只读岛民日记本")
        case("按人按日日记", "GET", "/diaries/06?day=2026-12-20", c, h)
        case("对照日记", "GET", "/diaries/06/compare?event_id=e01", c, h)
        case("日记空态", "GET", "/diaries/99?day=2026-12-20", c, h)

        print("\n权限切换（服务端授权后才可读）")
        ws.grant_view(wid, s["user_id"], "observer", "drill", cfg.at_iso())
        case("上帝视角关系证据", "GET", "/relationships/evidence?event_id=e01&view=observer", c, h)
        case("上帝视角只读快照", "GET", "/snapshot?day=2026-12-20&view=observer", c, h)

        print("\n时光模拟：创建 / 暂停 / 恢复 / 运行 / 清理")
        sim = case("创建 7 天模拟", "POST", "/simulations", c, h,
                   {"days": 7, "mode": "local", "token_limit": 0})["data"]
        sid = sim["id"]
        case("模拟状态", "GET", f"/simulations/{sid}", c, h)
        case("模拟暂停", "POST", f"/simulations/{sid}/pause", c, h)
        case("暂停时运行被拒", "POST", f"/simulations/{sid}/run", c, h, {}, expect=409)
        case("模拟恢复", "POST", f"/simulations/{sid}/resume", c, h)
        case("余额耗尽不生成", "POST", f"/simulations/{sid}/run", c, h, {"steps": 2})
        case("模拟清理", "DELETE", f"/simulations/{sid}", c, h)
        case("正式模式上游缺失", "POST", "/simulations", c, h,
             {"days": 30, "mode": "live"}, expect=400)

    out = Path(os.getenv("MORI_DRILL_OUTPUT", str(DB.parent))) / "r12_world_drill_evidence.json"
    out.write_text(json.dumps(EVIDENCE, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nDRILL_OK  cases={len(EVIDENCE['cases'])}  evidence={out.name}  db={DB}")
    facades.clear_facades()


if __name__ == "__main__":
    main()
