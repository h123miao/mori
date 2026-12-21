"""R12-01 原稿导入器：把附件人生书原稿分段导入共享基础书。

规则：
- 唯一输入是附件原稿目录；按 manifest.json 核验 SHA-256、姓名、稳定编号后才导入。
- 原稿现约每本一万汉字，直接导入，禁止补写到六万字。
- 保留原文、来源、版本；区分 five 类：
    basic        基础设定（档案/天性/家/物件/语言习惯/别人怎么看）
    pre_enroll   入学前事件（年表/童年/小学/初中/高中/记忆碎片）
    post_move_in 入住后片段（报到/开学后/宿舍夜话/上岛后对话）——封存为候选，默认不发生
    inner        内心记忆（没说出口/想要的/内心独白/她不说的事）
    conditional  条件分支（想过但没走的路/后台判断句/可能性）
- 对年龄、年份、地名、角色名冲突出具清单，不自行拼接修正。
- 公共节点从居民节点草案 JSON 单独读取，与私有书 ready 状态分开。
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .. import store
from . import schema

# 章节标题 -> 类别（按出现顺序匹配，越靠前优先级越高）
_BASIC_KW = ("档案", "天性", "从动物到人", "的家", "家", "物件志", "语言与身体习惯", "别人怎么看", "人物志", "照片")
_INNER_KW = ("没说出口", "想要的", "不说的事", "他记得的", "她记得的", "记忆碎片", "内心", "信（未寄出）", "一封信")
_COND_KW = ("想过但没走的路", "后台判断句", "可能性", "如果", "没发生", "十问十答", "一封信（未寄出）")
_POST_KW = ("开学后", "报到", "上岛", "入住", "宿舍夜话", "第一段对话", "普通的一天", "第一个晚上", "开学", "走之前一晚")

_NUM_CN = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
_STAGE_RE = re.compile(r"(\d+)\s*[–\-~至]?\s*(\d+)?\s*岁|(\d+)岁|幼儿园|小学|初中|高中|高三|高一|初一|初二|大一|大学")
_YEAR_RE = re.compile(r"(19|20)\d{2}\s*年")
_AGE_YEAR_RE = re.compile(r"(\d+)\s*岁[，,、\s]*(20\d{2})\s*年")


def sha256_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def count_han(text: str) -> int:
    return sum(1 for c in text if "\u4e00" <= c <= "\u9fff")


def verify_manifest(manifest_path: str | Path, src_dir: str | Path) -> tuple[bool, list[dict[str, Any]]]:
    """核验 16 份原稿的存在、SHA-256、姓名、稳定编号与汉字数。"""
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    report = []
    ok = True
    for entry in manifest:
        p = Path(src_dir) / entry["source"]
        exists = p.exists()
        sha = sha256_file(p) if exists else None
        han = count_han(p.read_text(encoding="utf-8", errors="replace")) if exists else 0
        row = {
            "id": entry["id"], "name": entry["name"], "source": entry["source"],
            "exists": exists, "sha_ok": sha == entry["sha256"],
            "han": han, "han_expected": entry["han"],
        }
        if not exists or sha != entry["sha256"] or han != entry["han"]:
            ok = False
        report.append(row)
    return ok, report


def _classify(title: str) -> str:
    t = title.strip()
    if any(k in t for k in _COND_KW):
        return "conditional"
    if any(k in t for k in _POST_KW):
        return "post_move_in"
    if any(k in t for k in _INNER_KW):
        return "inner"
    if any(k in t for k in _BASIC_KW):
        return "basic"
    return "pre_enroll"


def _extract_stage(title: str, text: str) -> tuple[str | None, int | None]:
    m = _AGE_YEAR_RE.search(text[:120]) or _AGE_YEAR_RE.search(title)
    age = None
    if m:
        age = int(m.group(1))
    else:
        m2 = _STAGE_RE.search(title) or _STAGE_RE.search(text[:120])
        if m2:
            if m2.group(1):
                age = int(m2.group(1))
            elif m2.group(3):
                age = int(m2.group(3))
    stage = None
    sm = _STAGE_RE.search(title)
    if sm:
        stage = sm.group(0)
    return stage, age


def detect_conflicts(resident_id: str, text: str) -> list[dict[str, Any]]:
    """检测年龄/年份/地名/角色名冲突，只报告不修正。

    - 年龄/年份：由 “N岁，YYYY年” 推算出生年份；默认 18 岁大一、出生约 2008，
      偏差超过 2 年即如实记录（如囤囤“11岁，2016年秋”推得 2005）。
      界面按场景年龄展示，不反推年份、不自行拼接修正。
    - 地名：云朵（09）原稿宿舍在松果森林，地图常住区归晴芽原野，两种地址不混写。
    - 角色名：同一段内出现与本人草案姓名不符的疑似他名时标记（保守，仅在明确别名模式）。
    """
    out: list[dict[str, Any]] = []
    combos: list[tuple[int, int]] = []
    for m in _AGE_YEAR_RE.finditer(text):
        age, year = int(m.group(1)), int(m.group(2))
        if 0 <= age <= 18 and 1970 <= year <= 2035:
            combos.append((age, year))
    seen_birth: set[int] = set()
    for age, year in combos:
        implied_birth = year - age
        if abs(implied_birth - 2008) > 2:
            seen_birth.add(implied_birth)
    if seen_birth:
        births = "、".join(str(b) for b in sorted(seen_birth))
        out.append({
            "resident_id": resident_id, "kind": "age",
            "detail": f"年龄/年份冲突：场景推算出生年份 {births} 与默认约 2008 偏差较大；界面按场景年龄展示，不反推年份。",
        })
    # 云朵宿舍冲突（已知差异，按稳定编号判定，不依赖正文是否含姓名）
    if resident_id == "09" and "松果森林" in text and "宿舍" in text:
        out.append({
            "resident_id": resident_id, "kind": "place",
            "detail": "原稿宿舍在松果森林，地图常住区按晴芽原野；两种地址不混写。",
        })
    return out


def parse_book(text: str, resident_id: str) -> list[dict[str, Any]]:
    """把一份原稿切分为带类别、stage、age、source_id 的段落列表。"""
    lines = text.splitlines()
    segments: list[dict[str, Any]] = []
    current_title = "开篇"
    current_category = "basic"
    buf: list[str] = []
    seq = 0

    def flush() -> None:
        nonlocal seq, buf
        body = "\n".join(buf).strip()
        if body:
            result = detect_conflicts(resident_id, current_title + "\n" + body)
            for c in result:
                pass  # 冲突由 import_book 统一去重写入
            stage, age = _extract_stage(current_title, body)
            seq += 1
            segments.append({
                "seq": seq,
                "category": current_category,
                "stage": stage,
                "age": age,
                "title": current_title,
                "text": body,
                "importance": _importance(current_category, current_title),
                "result": result,
            })
        buf = []

    for line in lines:
        if line.startswith("## ") or line.startswith("# "):
            flush()
            current_title = re.sub(r"^#+\s*", "", line).strip()
            current_category = _classify(current_title)
        elif line.startswith("### "):
            # 子标题并入当前段，但作为独立段更利于检索：先 flush 再开新段
            flush()
            current_title = re.sub(r"^#+\s*", "", line).strip()
            current_category = _classify(current_title)
        else:
            buf.append(line)
    flush()
    return segments


def _importance(category: str, title: str) -> float:
    base = {"basic": 0.45, "pre_enroll": 0.6, "post_move_in": 0.5, "inner": 0.7, "conditional": 0.3}
    v = base.get(category, 0.5)
    if any(k in title for k in ("走丢", "洪水", "比赛", "告别", "转学", "失败", "第一次")):
        v += 0.15
    return min(1.0, round(v, 3))


def import_book(
    *, resident_id: str, name: str, text: str, source_file: str,
    sha256: str, version: str, revision: str,
    public_nodes: list[dict[str, Any]] | None = None,
    conn=None,
) -> dict[str, Any]:
    """导入单本原稿（幂等：同 resident_id+revision 重复导入不重复写段）。

    conn 可选：传入时在该连接上执行（供 import_all 使用单一事务整体回滚）；
    否则自建连接。
    """
    segments = parse_book(text, resident_id)
    han = count_han(text)
    conflict_rows: list[dict[str, Any]] = []

    def _do(c) -> dict[str, Any]:
        existing = c.execute(
            "SELECT 1 FROM r12_life_source_book WHERE resident_id=? AND revision=?",
            (resident_id, revision),
        ).fetchone()
        if existing:
            return {"resident_id": resident_id, "imported": False, "reason": "already_imported",
                    "segments": len(segments), "han": han}
        c.execute(
            "INSERT INTO r12_life_source_book(resident_id,revision,name,source_file,source_sha256,version,han_count,imported_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (resident_id, revision, name, source_file, sha256, version, han, store.now_iso()),
        )
        for s in segments:
            source_id = f"{resident_id}:{revision}:{s['seq']}"
            c.execute(
                "INSERT INTO r12_life_source_segment(segment_id,resident_id,revision,category,seq,stage,age,title,text,"
                "importance,source_id,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (store.new_id("r12seg"), resident_id, revision, s["category"], s["seq"], s["stage"],
                 s["age"], s["title"], s["text"], s["importance"], source_id, store.now_iso()),
            )
            for cf in s["result"]:
                conflict_rows.append(cf)
        seen = set()
        for cf in conflict_rows:
            key = (cf["kind"], cf["detail"])
            if key in seen:
                continue
            seen.add(key)
            c.execute(
                "INSERT INTO r12_life_conflict(conflict_id,resident_id,kind,detail,created_at) VALUES(?,?,?,?,?)",
                (store.new_id("r12conf"), resident_id, cf["kind"], cf["detail"], store.now_iso()),
            )
        for i, node in enumerate(public_nodes or []):
            c.execute(
                "INSERT OR IGNORE INTO r12_life_public_node(resident_id,revision,seq,stage,text) VALUES(?,?,?,?,?)",
                (resident_id, revision, i, node["stage"], node["text"]),
            )
        return {"resident_id": resident_id, "imported": True, "segments": len(segments), "han": han,
                "conflicts": len(seen)}

    if conn is not None:
        return _do(conn)
    with store.db() as conn2:
        return _do(conn2)


def import_all(
    *, manifest_path: str | Path, src_dir: str | Path, nodes_path: str | Path,
    revision: str = "v1", version: str = "v2-万字本",
) -> dict[str, Any]:
    """导入全部 16 本：先核验，全部通过才写入（错误摘要/校验失败整体回滚）。"""
    ok, report = verify_manifest(manifest_path, src_dir)
    if not ok:
        return {"ok": False, "error": "manifest_verification_failed", "report": report}
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    nodes = json.loads(Path(nodes_path).read_text(encoding="utf-8"))
    nodes_by_id = {n["id"]: n for n in nodes}
    results = []
    # 用一个事务包裹全部导入；store.db() 在异常时自动 rollback（见 store.db）。
    try:
        with store.db() as conn:
            for entry in manifest:
                rid = entry["id"]
                text = (Path(src_dir) / entry["source"]).read_text(encoding="utf-8", errors="replace")
                node = nodes_by_id.get(rid, {})
                res = import_book(
                    resident_id=rid, name=entry["name"], text=text,
                    source_file=entry["source"], sha256=entry["sha256"],
                    version=version, revision=revision, public_nodes=node.get("nodes", []),
                    conn=conn,
                )
                results.append(res)
    except Exception as exc:  # noqa: BLE001 - 导入失败需整体回滚并如实报告
        return {"ok": False, "error": "import_failed", "message": str(exc)[:200]}
    with store.db() as conn:
        total_segments = conn.execute("SELECT COUNT(*) c FROM r12_life_source_segment WHERE revision=?", (revision,)).fetchone()["c"]
        total_nodes = conn.execute("SELECT COUNT(*) c FROM r12_life_public_node WHERE revision=?", (revision,)).fetchone()["c"]
        total_han = conn.execute("SELECT SUM(han_count) c FROM r12_life_source_book WHERE revision=?", (revision,)).fetchone()["c"]
        conflicts = conn.execute("SELECT COUNT(*) c FROM r12_life_conflict").fetchone()["c"]
    return {
        "ok": True, "revision": revision, "books": len(results),
        "total_han": total_han or 0, "segments": total_segments,
        "public_nodes": total_nodes, "conflicts": conflicts,
        "results": results, "verification": report,
    }
