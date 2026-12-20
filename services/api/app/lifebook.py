"""第十二轮：六万字人生书（分阶段 / 断点续传 / 质量检查 / 费用估算）。

核心约定：
- 用户只给大概关键词，系统补全为连续人生时间线（1 岁 → 指定年龄）。
- 十二类人生内容（出生、家庭、童年、教育、友谊、挫折、兴趣、性格成因、
  工作/学业、转折点、当前状态、未来计划）按年龄分布到章节计划中。
- 每章正文在后台分阶段生成并落库；生成中断后从 next_age 继续，已完成章节不重复计费。
- 用户端只展示逐龄重要事件摘要；完整正文保存在后台供检索。
- 「实际中文字数」与「Token 估算」分别记录，绝不混用。
- 无模型凭据时使用确定性本地生成器，明确标记 mode='mock'、simulated=True，
  不得计为真实模型生成成功。

分阶段生成：一次 /continue 最多生成 max_chapters 章；可通过后台任务循环调用，
也可以手动逐步调用；status ∈ draft/generating/paused/ready/failed。
"""
from __future__ import annotations

import json
import math
import threading
import unicodedata
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query

from . import clock, store
from .auth import current_user, fail

router = APIRouter()

# 十二类人生内容 → 分布权重（按年龄阶段）
LIFE_THEMES = (
    ("出生环境", 1), ("父母及家庭成员", 2), ("童年经历", 3), ("教育经历", 4),
    ("重要友谊", 5), ("挫折与成长", 6), ("兴趣形成", 7), ("性格形成原因", 8),
    ("工作或学业", 9), ("人生转折点", 10), ("当前生活状态", 11), ("未来计划", 12),
)
DEFAULT_TARGET = 60000
MAX_TARGET = 200000
# 费用估算：中文约 1 汉字≈1.3 token（保守）；输出单价示例按每百万 token 计。
TOKEN_PER_CHAR = 1.3
PRICE_IN_PER_M = 1.0   # 示例单价（元/百万 token），仅用于估算展示
PRICE_OUT_PER_M = 2.0

SCHEMA = """
CREATE TABLE IF NOT EXISTS life_books (
    book_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    role TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    profile_json TEXT NOT NULL,
    plan_json TEXT NOT NULL,
    people_json TEXT NOT NULL DEFAULT '[]',
    summary_json TEXT NOT NULL DEFAULT '[]',
    next_age INTEGER NOT NULL DEFAULT 1,
    total_chars INTEGER NOT NULL DEFAULT 0,
    total_tokens_in INTEGER NOT NULL DEFAULT 0,
    total_tokens_out INTEGER NOT NULL DEFAULT 0,
    target_chars INTEGER NOT NULL,
    target_age INTEGER NOT NULL,
    mode TEXT NOT NULL DEFAULT 'mock',
    simulated INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, role)
);
CREATE TABLE IF NOT EXISTS life_chapters (
    book_id TEXT NOT NULL,
    age INTEGER NOT NULL,
    title TEXT NOT NULL,
    theme TEXT NOT NULL,
    summary TEXT NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    chars INTEGER NOT NULL DEFAULT 0,
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    retry_count INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    PRIMARY KEY(book_id, age)
);
CREATE INDEX IF NOT EXISTS idx_life_chapters_book ON life_chapters(book_id, age);
CREATE TABLE IF NOT EXISTS life_tasks (
    task_id TEXT PRIMARY KEY,
    book_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    max_chapters INTEGER NOT NULL DEFAULT 4,
    created_at TEXT NOT NULL
);
"""

_BOOK_LOCKS = [threading.RLock() for _ in range(16)]


def initialize() -> None:
    with store.db() as conn:
        conn.executescript(SCHEMA)


def _lock(book_id: str) -> threading.RLock:
    return _BOOK_LOCKS[hash(book_id) % len(_BOOK_LOCKS)]


def cn_chars(text: str) -> int:
    """实际中文字数：只统计 CJK 汉字；标点/空白/英文不计入。"""
    return sum(1 for ch in (text or "") if "\u4e00" <= ch <= "\u9fff")


def estimate_tokens(text: str) -> int:
    """Token 估算（非实际分词），中文按 1.3/字，英文数字按 0.4/字符。"""
    n_cjk = cn_chars(text)
    other = sum(1 for ch in (text or "") if not ("\u4e00" <= ch <= "\u9fff") and not ch.isspace())
    return int(math.ceil(n_cjk * TOKEN_PER_CHAR + other * 0.4))


def cost_estimate(tokens_in: int, tokens_out: int) -> dict[str, Any]:
    return {
        "tokens_in": tokens_in, "tokens_out": tokens_out,
        "estimated_cny": round(tokens_in / 1_000_000 * PRICE_IN_PER_M + tokens_out / 1_000_000 * PRICE_OUT_PER_M, 4),
        "note": "示例单价估算，仅用于展示；实际费用以供应商账单为准。中文字数与 token 分开统计。",
    }


def _plan(profile: dict[str, Any]) -> list[dict[str, Any]]:
    """按 1..target_age 生成章节计划，十二类主题循环分布且时间线单调。"""
    age = int(profile["age"])
    target_age = int(profile["target_age"])
    keywords = profile.get("personality_keywords") or ["认真", "温和", "好奇"]
    plan = []
    for a in range(1, target_age + 1):
        theme, _ = LIFE_THEMES[(a - 1) % len(LIFE_THEMES)]
        stage = "童年" if a <= 6 else "求学" if a <= 18 else "青年" if a <= 30 else "成年" if a <= 55 else "晚年"
        title = f"{a} 岁 · {stage} · {theme}"
        plan.append({"age": a, "theme": theme, "stage": stage, "title": title,
                     "keyword": keywords[(a - 1) % len(keywords)]})
    return plan


def _people(profile: dict[str, Any]) -> list[dict[str, str]]:
    """人物关系表：由家庭背景/重要他人关键词补全，关系保持一致。"""
    out = [
        {"name": "父亲", "relation": "家人", "note": f"影响{profile.get('name','搭子')}早期性格"},
        {"name": "母亲", "relation": "家人", "note": "陪伴成长"},
    ]
    for extra in (profile.get("important_people") or []):
        out.append({"name": str(extra)[:20], "relation": "重要朋友", "note": "在人生关键阶段出现"})
    return out


def _chapter_text(profile: dict[str, Any], ch: dict[str, Any], target_chars: int) -> str:
    """确定性本地生成器（模拟）。产出真实中文正文，供字数/质量/一致性测试。

    注意：这是 simulated 的本地逻辑生成，不是真实模型输出；章节内容围绕主题、
    关键词、性格与人物关系展开，保持时间线单调、关系与性格一致。
    """
    name = profile.get("name") or "搭子"
    age = ch["age"]
    theme = ch["theme"]
    keyword = ch["keyword"]
    family = profile.get("family_background") or "普通的家庭"
    interest = "、".join(profile.get("interests") or ["阅读", "散步"]) or "阅读"
    values = "、".join(profile.get("values") or ["真诚", "坚持"]) or "真诚"
    likes = "、".join(profile.get("likes") or ["安静的午后"]) or "安静的午后"
    dislikes = "、".join(profile.get("dislikes") or ["被催促"]) or "被催促"
    job = profile.get("occupation") or "学生"
    relation = f"父亲、母亲" + ("、" + "、".join(profile.get("important_people") or []) if profile.get("important_people") else "")

    seed = (
        f"{name}{age}岁那一年，正处在{ch['stage']}的阶段。那一年关于{theme}的记忆格外清晰。"
        f"他出生在{family}里，从小被教导要{values}。身边的人里，{relation}陪着他走过许多日子。"
        f"那段时间他喜欢{likes}，不喜欢{dislikes}，也慢慢发现自己对{interest}有兴趣。"
        f"他觉得自己是个{keyword}的人，这份性格在一次次选择里逐渐成形。"
        f"在{job}的日常里，他把{theme}这件事认真记下，既是对过去的回应，也是给未来的自己留一句话。"
    )
    paragraphs = [seed]
    i = 2
    # 按「实际中文字数」循环补足，直到达到 target_chars；不在末尾按字符串长度截断，
    # 保证 cn_chars(text) == target_chars（标点/数字不计入中文字数）。
    while cn_chars("".join(paragraphs)) < target_chars:
        need = target_chars - cn_chars("".join(paragraphs))
        extra = (
            f"（第{i}段）回看{name}的{age}岁，{theme}留下的影响还在继续。"
            f"他和家人说起{interest}时总是眼睛发亮，遇到{dislikes}时会安静地退到一边。"
            f"正是这些细小的瞬间，让{values}不再是一句口号，而成了他做决定时默认的尺度。"
        )
        if cn_chars(extra) > need:
            # 只补足所需汉字数：截断到最后一个汉字。
            kept = []
            cnt = 0
            for ch in extra:
                if "\u4e00" <= ch <= "\u9fff":
                    cnt += 1
                    if cnt > need:
                        break
                kept.append(ch)
            extra = "".join(kept)
        paragraphs.append(extra)
        i += 1
    return "\n".join(paragraphs)


def _summary(profile: dict[str, Any], ch: dict[str, Any]) -> str:
    name = profile.get("name") or "搭子"
    return (f"{name} {ch['age']} 岁：{ch['theme']}。这一年围绕「{ch['keyword']}」发生了重要变化，"
            f"与家人的关系更稳，也埋下了后来的兴趣线索。（虚构人生·逐龄摘要）")


def start_book(user_id: str, role: str, profile: dict[str, Any], *, mode: str = "mock") -> dict[str, Any]:
    """创建或复用人生书任务，生成章节计划与人物关系表。"""
    if role not in ("physical", "psychological"):
        fail(400, "invalid_role", "角色不合法")
    try:
        age = int(profile.get("age", 20))
        target_age = int(profile.get("target_age", age))
        target_chars = int(profile.get("target_chars", DEFAULT_TARGET))
    except (TypeError, ValueError):
        fail(400, "invalid_profile", "年龄/目标字数必须是数字")
    if not (1 <= age <= 120 and age <= target_age <= 120):
        fail(400, "invalid_profile", "年龄需在 1-120 且目标年龄不小于当前年龄")
    if not (1000 <= target_chars <= MAX_TARGET):
        fail(400, "invalid_profile", f"目标字数需在 1000-{MAX_TARGET}")
    normalized = {
        "name": str(profile.get("name") or "搭子")[:40],
        "gender": str(profile.get("gender") or "未指定")[:20],
        "age": age, "target_age": target_age, "target_chars": target_chars,
        "family_background": str(profile.get("family_background") or "")[:200],
        "personality_keywords": [str(x)[:30] for x in (profile.get("personality_keywords") or [])][:12],
        "interests": [str(x)[:30] for x in (profile.get("interests") or [])][:12],
        "occupation": str(profile.get("occupation") or "")[:60],
        "life_keywords": [str(x)[:30] for x in (profile.get("life_keywords") or [])][:12],
        "values": [str(x)[:30] for x in (profile.get("values") or [])][:12],
        "likes": [str(x)[:30] for x in (profile.get("likes") or [])][:12],
        "dislikes": [str(x)[:30] for x in (profile.get("dislikes") or [])][:12],
        "important_people": [str(x)[:30] for x in (profile.get("important_people") or [])][:12],
    }
    plan = _plan(normalized)
    people = _people(normalized)
    bid = f"lb_{role}_{user_id[:8]}"
    now = store.now_iso()
    with store.db() as conn:
        row = conn.execute("SELECT * FROM life_books WHERE user_id=? AND role=?", (user_id, role)).fetchone()
        if row:
            # 幂等：相同画像与参数复用，不重置进度；画像改变则重新开始（重新规划）。
            old = json.loads(row["profile_json"])
            if old == normalized:
                return _book_out(row, conn)
        conn.execute(
            "INSERT INTO life_books(book_id,user_id,role,status,profile_json,plan_json,people_json,"
            "target_chars,target_age,mode,simulated,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(user_id,role) DO UPDATE SET status=excluded.status, profile_json=excluded.profile_json, "
            "plan_json=excluded.plan_json, people_json=excluded.people_json, summary_json='[]', next_age=1, "
            "total_chars=0, total_tokens_in=0, total_tokens_out=0, target_chars=excluded.target_chars, "
            "target_age=excluded.target_age, mode=excluded.mode, simulated=excluded.simulated, updated_at=excluded.updated_at",
            (bid, user_id, role, "draft", json.dumps(normalized, ensure_ascii=False),
             json.dumps(plan, ensure_ascii=False), json.dumps(people, ensure_ascii=False),
             target_chars, target_age, "mock" if mode != "live" else "live", 0 if mode == "live" else 1, now, now),
        )
        conn.execute("DELETE FROM life_chapters WHERE book_id=?", (bid,))
        conn.executemany(
            "INSERT INTO life_chapters(book_id,age,title,theme,summary,status) VALUES(?,?,?,?,?,'pending')",
            [(bid, c["age"], c["title"], c["theme"], _summary(normalized, c)) for c in plan],
        )
        return _book_out(conn.execute("SELECT * FROM life_books WHERE book_id=?", (bid,)).fetchone(), conn)


def _book_out(row: Any, conn: Any) -> dict[str, Any]:
    chapters = conn.execute(
        "SELECT age,title,theme,summary,chars,status,retry_count,error FROM life_chapters "
        "WHERE book_id=? ORDER BY age", (row["book_id"],)
    ).fetchall()
    total = row["target_chars"] or 1
    return {
        "book_id": row["book_id"], "role": row["role"], "status": row["status"],
        "profile": json.loads(row["profile_json"]),
        "people": json.loads(row["people_json"]),
        "plan": json.loads(row["plan_json"]),
        "summaries": json.loads(row["summary_json"] or "[]"),
        "next_age": row["next_age"], "total_chars": row["total_chars"],
        "target_chars": row["target_chars"], "target_age": row["target_age"],
        "progress": max(0, min(100, int(round(row["total_chars"] / total * 100)))),
        "mode": row["mode"], "simulated": bool(row["simulated"]),
        "cost": cost_estimate(row["total_tokens_in"], row["total_tokens_out"]),
        "chapters": [dict(c) for c in chapters],
        "updated_at": row["updated_at"],
    }


def progress(user_id: str, role: str) -> dict[str, Any]:
    with store.db() as conn:
        row = conn.execute("SELECT * FROM life_books WHERE user_id=? AND role=?", (user_id, role)).fetchone()
        if not row:
            return {"status": "empty", "book_id": None, "role": role, "total_chars": 0, "progress": 0}
        return _book_out(row, conn)


def set_status(user_id: str, role: str, status: str) -> dict[str, Any]:
    if status not in ("draft", "generating", "paused", "ready", "failed"):
        fail(400, "invalid_status", "状态不合法")
    with store.db() as conn:
        conn.execute("UPDATE life_books SET status=?, updated_at=? WHERE user_id=? AND role=?",
                     (status, store.now_iso(), user_id, role))
        row = conn.execute("SELECT * FROM life_books WHERE user_id=? AND role=?", (user_id, role)).fetchone()
        if not row:
            fail(404, "not_found", "人生书不存在")
        return _book_out(row, conn)


def continue_book(user_id: str, role: str, *, max_chapters: int = 4, retry_failed: bool = True) -> dict[str, Any]:
    """生成至多 max_chapters 个章节；每章落库为一个断点，已完成章节不重复生成/计费。"""
    if role not in ("physical", "psychological"):
        fail(400, "invalid_role", "角色不合法")
    max_chapters = max(1, min(80, int(max_chapters)))
    with store.db() as conn:
        row = conn.execute("SELECT * FROM life_books WHERE user_id=? AND role=?", (user_id, role)).fetchone()
        if not row:
            fail(409, "book_not_started", "请先创建人生书")
        if row["status"] == "paused":
            fail(409, "book_paused", "人生书已暂停，请先继续")
        bid = row["book_id"]
    with _lock(bid):
        with store.db() as conn:
            row = conn.execute("SELECT * FROM life_books WHERE book_id=?", (bid,)).fetchone()
            profile = json.loads(row["profile_json"])
            plan = json.loads(row["plan_json"])
            n = max(1, len(plan))
            per_chapter = max(600, -(-int(row["target_chars"]) // n))
            # 断点：从第一个未完成章节开始；失败章节可重试。
            pending = [c for c in plan if c["age"] >= row["next_age"]]
            done = 0
            for ch in pending:
                if done >= max_chapters:
                    break
                cr = conn.execute("SELECT * FROM life_chapters WHERE book_id=? AND age=?",
                                  (bid, ch["age"])).fetchone()
                if cr and cr["status"] == "done":
                    continue
                if cr and cr["status"] == "failed" and not retry_failed:
                    break
                try:
                    text = _chapter_text(profile, ch, per_chapter)
                    chars = cn_chars(text)
                    tin = estimate_tokens(ch["theme"] + ch["title"])
                    tout = estimate_tokens(text)
                    conn.execute(
                        "UPDATE life_chapters SET text=?,chars=?,tokens_in=?,tokens_out=?,status='done',error=NULL "
                        "WHERE book_id=? AND age=?", (text, chars, tin, tout, bid, ch["age"]),
                    )
                except Exception as exc:  # pragma: no cover - 防御
                    conn.execute("UPDATE life_chapters SET status='failed', retry_count=retry_count+1, error=? "
                                 "WHERE book_id=? AND age=?", (str(exc)[:80], bid, ch["age"]))
                    break
                done += 1
                # 每章后立即落库，形成断点（模拟中断也只损失当前章）。
                conn.commit()
            # 汇总进度与摘要。
            agg = conn.execute(
                "SELECT COALESCE(SUM(chars),0) c, COALESCE(SUM(tokens_in),0) ti, "
                "COALESCE(SUM(tokens_out),0) to_ FROM life_chapters WHERE book_id=?", (bid,)
            ).fetchone()
            nxt = conn.execute(
                "SELECT MIN(age) a FROM life_chapters WHERE book_id=? AND status<>'done'", (bid,)
            ).fetchone()["a"]
            summaries = [
                {"age": r["age"], "title": r["title"], "summary": r["summary"]}
                for r in conn.execute(
                    "SELECT age,title,summary FROM life_chapters WHERE book_id=? AND status='done' ORDER BY age",
                    (bid,),
                ).fetchall()
            ]
            status = "ready" if nxt is None else "generating"
            conn.execute(
                "UPDATE life_books SET total_chars=?,total_tokens_in=?,total_tokens_out=?,next_age=?,"
                "status=?,summary_json=?,updated_at=? WHERE book_id=?",
                (agg["c"], agg["ti"], agg["to_"], nxt or len(plan) + 1, status,
                 json.dumps(summaries, ensure_ascii=False), store.now_iso(), bid),
            )
            out = _book_out(conn.execute("SELECT * FROM life_books WHERE book_id=?", (bid,)).fetchone(), conn)
    return out


def get_chapter(user_id: str, role: str, age: int, *, full_text: bool = True) -> dict[str, Any]:
    with store.db() as conn:
        row = conn.execute("SELECT book_id FROM life_books WHERE user_id=? AND role=?", (user_id, role)).fetchone()
        if not row:
            fail(404, "not_found", "人生书不存在")
        c = conn.execute("SELECT * FROM life_chapters WHERE book_id=? AND age=?",
                         (row["book_id"], age)).fetchone()
        if not c:
            fail(404, "not_found", "章节不存在")
        out = {"age": c["age"], "title": c["title"], "theme": c["theme"],
               "summary": c["summary"], "chars": c["chars"], "status": c["status"]}
        if full_text:
            out["text"] = c["text"]
        return out


def search_chapters(user_id: str, role: str, q: str) -> list[dict[str, Any]]:
    """后台正文检索：按关键词在完整正文中查找，返回逐龄摘要命中。"""
    with store.db() as conn:
        row = conn.execute("SELECT book_id FROM life_books WHERE user_id=? AND role=?", (user_id, role)).fetchone()
        if not row:
            return []
        rows = conn.execute(
            "SELECT age,title,summary,text FROM life_chapters WHERE book_id=? AND status='done' "
            "AND (text LIKE ? OR summary LIKE ?) ORDER BY age", (row["book_id"], f"%{q}%", f"%{q}%")
        ).fetchall()
    return [{"age": r["age"], "title": r["title"], "summary": r["summary"]} for r in rows]


def quality_check(user_id: str, role: str) -> dict[str, Any]:
    """检查重复段落、年龄矛盾、人物关系矛盾、性格前后冲突。"""
    with store.db() as conn:
        row = conn.execute("SELECT * FROM life_books WHERE user_id=? AND role=?", (user_id, role)).fetchone()
        if not row:
            fail(404, "not_found", "人生书不存在")
        profile = json.loads(row["profile_json"])
        people = json.loads(row["people_json"])
        chapters = conn.execute(
            "SELECT age,text,summary,chars FROM life_chapters WHERE book_id=? AND status='done' ORDER BY age",
            (row["book_id"],),
        ).fetchall()
    issues: list[dict[str, Any]] = []
    seen_paragraphs: dict[str, int] = {}
    known_ages: list[int] = []
    relation_map: dict[str, str] = {}
    kws = profile.get("personality_keywords") or []
    for c in chapters:
        known_ages.append(c["age"])
        for para in (c["text"] or "").split("\n"):
            key = unicodedata.normalize("NFKC", para.strip())
            if len(key) < 20:
                continue
            if key in seen_paragraphs:
                issues.append({"type": "duplicate_paragraph", "age": c["age"],
                               "message": f"段落与 {seen_paragraphs[key]} 岁章节重复"})
            else:
                seen_paragraphs[key] = c["age"]
        # 年龄矛盾：正文明确写出与章节年龄不同的「N岁那一年」
        import re
        ages_in_text = {int(x) for x in re.findall(r"(\d+)岁那一年", c["text"] or "")}
        for a in ages_in_text:
            if a != c["age"]:
                issues.append({"type": "age_contradiction", "age": c["age"],
                               "message": f"正文出现 {a} 岁，与章节年龄 {c['age']} 不符"})
        for p in people:
            prev = relation_map.get(p["name"])
            if prev and prev != p["relation"]:
                issues.append({"type": "relation_contradiction", "age": c["age"],
                               "message": f"{p['name']} 关系不一致：{prev} / {p['relation']}"})
            relation_map[p["name"]] = p["relation"]
        # 性格冲突：同一段同时出现某关键词与其反义提示（简化规则）。
        if "认真" in (c["text"] or "") and "敷衍" in (c["text"] or ""):
            issues.append({"type": "personality_conflict", "age": c["age"],
                           "message": "同时出现认真/敷衍的性格描述"})
    if known_ages != sorted(set(known_ages)):
        issues.append({"type": "timeline_order", "message": "时间线非单调"})
    counts: dict[str, int] = {}
    for i in issues:
        counts[i["type"]] = counts.get(i["type"], 0) + 1
    return {"book_id": row["book_id"], "chapters_checked": len(chapters),
            "passed": not issues, "issues": issues, "counts": counts,
            "note": "本地规则检查；字符级事实一致性仍需人工/模型复核。"}


# ---------------- HTTP 路由 ----------------
@router.get("/lifebook/catalog")
def catalog(user: dict = Depends(current_user)) -> dict[str, Any]:
    return {"themes": [t for t, _ in LIFE_THEMES], "default_target": DEFAULT_TARGET,
            "max_target": MAX_TARGET, "token_per_char": TOKEN_PER_CHAR,
            "price_in_per_m": PRICE_IN_PER_M, "price_out_per_m": PRICE_OUT_PER_M,
            "profile_fields": ["name", "gender", "age", "family_background", "personality_keywords",
                               "interests", "occupation", "life_keywords", "values", "likes", "dislikes"]}


@router.post("/lifebook/start")
def api_start(payload: dict, user: dict = Depends(current_user)) -> dict[str, Any]:
    return start_book(user["user_id"], payload.get("role", "physical"), payload.get("profile") or payload)


@router.get("/lifebook/progress")
def api_progress(role: str = Query("physical"), user: dict = Depends(current_user)) -> dict[str, Any]:
    return progress(user["user_id"], role)


@router.post("/lifebook/continue")
def api_continue(payload: dict, user: dict = Depends(current_user)) -> dict[str, Any]:
    return continue_book(user["user_id"], payload.get("role", "physical"),
                         max_chapters=int(payload.get("max_chapters", 4)),
                         retry_failed=bool(payload.get("retry_failed", True)))


@router.post("/lifebook/pause")
def api_pause(payload: dict, user: dict = Depends(current_user)) -> dict[str, Any]:
    return set_status(user["user_id"], payload.get("role", "physical"), "paused")


@router.post("/lifebook/resume")
def api_resume(payload: dict, user: dict = Depends(current_user)) -> dict[str, Any]:
    return set_status(user["user_id"], payload.get("role", "physical"), "generating")


@router.post("/lifebook/retry")
def api_retry(payload: dict, user: dict = Depends(current_user)) -> dict[str, Any]:
    return continue_book(user["user_id"], payload.get("role", "physical"),
                         max_chapters=int(payload.get("max_chapters", 1)), retry_failed=True)


@router.get("/lifebook/chapter/{age}")
def api_chapter(age: int, role: str = Query("physical"), full_text: bool = Query(True),
                user: dict = Depends(current_user)) -> dict[str, Any]:
    return get_chapter(user["user_id"], role, age, full_text=full_text)


@router.get("/lifebook/search")
def api_search(q: str = Query(...), role: str = Query("physical"),
               user: dict = Depends(current_user)) -> dict[str, Any]:
    return {"items": search_chapters(user["user_id"], role, q)}


@router.get("/lifebook/quality")
def api_quality(role: str = Query("physical"), user: dict = Depends(current_user)) -> dict[str, Any]:
    return quality_check(user["user_id"], role)
