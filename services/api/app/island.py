"""森屿岛的北京时间日程。只有后台和选角写日程，查看快照不会推动时间。"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from contextlib import suppress
from datetime import date, timedelta
from sqlite3 import Connection

from fastapi import APIRouter, Depends, Query

from . import animals, clock, store
from .auth import current_user, fail
from .island_story import PLACES, make_plan

router = APIRouter()
ZONE = "Asia/Shanghai"
log = logging.getLogger(__name__)
SCHEMA = """
CREATE TABLE IF NOT EXISTS island_days (
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    pair TEXT NOT NULL,
    plan TEXT NOT NULL,
    PRIMARY KEY (user_id, day)
);
CREATE INDEX IF NOT EXISTS idx_island_days_pair ON island_days(user_id,pair,day);
CREATE INDEX IF NOT EXISTS idx_task_achievement ON task_events(user_id,status,confirmed_on);

-- 生成手账时的感受来自私聊，只有用户主动改写过的感受可以视作本人填写。
-- 只保留指针，不复制文字。改摘要或勾选待办都不算改写感受。
CREATE TABLE IF NOT EXISTS island_mood_edits (
    entry_id TEXT UNIQUE NOT NULL REFERENCES journal_entries(id) ON DELETE CASCADE
);
CREATE TRIGGER IF NOT EXISTS island_mark_mood
AFTER UPDATE OF feelings ON journal_entries
WHEN NEW.feelings <> OLD.feelings
BEGIN
    INSERT OR REPLACE INTO island_mood_edits(entry_id) VALUES(NEW.id);
END;
"""


def initialize():
    with store.db() as conn:
        conn.executescript(SCHEMA)
        # 只迁移旧目录角色，保留自定义信息、昵称、年龄、成长日和既有日记。
        rows = conn.execute(
            "SELECT user_id,role,animal_id,animal_species,animal_json,name,island_region "
            "FROM companions WHERE animal_id IS NOT NULL"
        ).fetchall()
        for row in rows:
            card = animals.animal_by_id(row["animal_id"])
            if not card:
                continue
            if row["animal_species"] in ("鲨鱼", "鸭子", "小鹿", "鹿"):
                data = store.companion_animal(dict(row)) or {}
                card = animals.make_custom_animal({
                    **data, "species": row["animal_species"], "name": row["name"],
                    "region": row["island_region"],
                })
            elif row["island_region"] == card["region"]:
                continue
            conn.execute(
                "UPDATE companions SET animal_id=?,island_region=?,island_region_key=?,"
                "island_region_function=?,animal_json=? WHERE user_id=? AND role=?",
                (card["id"], card["region"], card["region_key"], card["region_function"],
                 json.dumps(card, ensure_ascii=False), row["user_id"], row["role"]),
            )


def schedule_user(user_id: str):
    today = clock.local_date(ZONE)
    with store.db() as conn:
        # 多 worker 可同时启动。选角和编排之间串行化，同一账号每天只有一份。
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute(
            "SELECT animal_id,animal_json FROM companions "
            "WHERE user_id=? AND animal_id IS NOT NULL ORDER BY role", (user_id,),
        )
        pair = [animals.animal_by_id(r["animal_id"]) or store.companion_animal(dict(r)) for r in rows]
        if len(pair) != 2 or not all(pair):
            return
        key = json.dumps([card["id"] for card in pair], ensure_ascii=False)
        last = conn.execute(
            "SELECT day,pair FROM island_days WHERE user_id=? AND day<=? ORDER BY day DESC LIMIT 1",
            (user_id, today.isoformat()),
        ).fetchone()
        start_day = today
        if last and last["pair"] == key:
            start_day = date.fromisoformat(last["day"]) + timedelta(days=1)
        if start_day > today:
            return
        count = conn.execute(
            "SELECT COUNT(*) FROM island_days WHERE user_id=? AND pair=? AND day<?",
            (user_id, key, start_day.isoformat()),
        ).fetchone()[0]
        # 服务停机后补齐缺失日。换角仅重排当天，不改历史。
        for offset in range((today - start_day).days + 1):
            day = start_day + timedelta(days=offset)
            plan = make_plan(day, pair, count + offset, user_id)
            conn.execute(
                "INSERT INTO island_days(user_id,day,pair,plan) VALUES(?,?,?,?) "
                "ON CONFLICT(user_id,day) DO UPDATE SET pair=excluded.pair,plan=excluded.plan",
                (user_id, day.isoformat(), key, json.dumps(plan, ensure_ascii=False)),
            )


def schedule_all():
    with store.db() as conn:
        users = conn.execute(
            "SELECT user_id FROM companions WHERE animal_id IS NOT NULL "
            "AND NOT EXISTS (SELECT 1 FROM island_days i WHERE i.user_id=companions.user_id AND i.day=? AND json_extract(i.pair, CASE companions.role WHEN 'physical' THEN '$[0]' ELSE '$[1]' END)=companions.animal_id) "
            "GROUP BY user_id", (clock.local_date(ZONE).isoformat(),),
        ).fetchall()
    for row in users:
        try:
            schedule_user(row["user_id"])
        except Exception:
            log.exception("岛屿日程生成失败，下次巡检重试")


async def _periodic():
    while True:
        await asyncio.sleep(30)
        try:
            await asyncio.to_thread(schedule_all)
        except Exception:
            log.exception("岛屿日程巡检失败")


async def start():
    await asyncio.to_thread(initialize)
    await asyncio.to_thread(schedule_all)
    return asyncio.create_task(_periodic())


async def stop(task):
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


def _growth(conn: Connection, uid: str, day: str) -> list[int]:
    # 去重依据是已达成的任务 ID。跳过、重复确认、到期均不会扣除或重复增加。
    done = conn.execute(
        "SELECT DISTINCT t.id,t.title FROM task_events e JOIN tasks t "
        "ON t.id=e.task_id AND t.user_id=e.user_id "
        "WHERE e.user_id=? AND e.status='completed' AND e.confirmed_on<=?",
        (uid, day),
    ).fetchall()

    def count(words):
        return sum(bool(re.search(words, row["title"])) for row in done)

    moods = conn.execute(
        "SELECT COUNT(*) FROM ("
        "SELECT day FROM diaries WHERE user_id=? AND day<=? AND status='confirmed' "
        "AND kind='psychological' AND origin='user' AND is_example=0 "
        "UNION SELECT day FROM journal_entries LEFT JOIN island_mood_edits ON entry_id=id WHERE user_id=? AND day<=? AND trim(feelings)<>'' AND (mode_used='manual' OR entry_id IS NOT NULL) "
        "UNION SELECT d.day FROM onboarding_profiles o JOIN diaries d ON d.id=o.draft_diary_id "
        "AND d.user_id=o.user_id WHERE o.user_id=? AND d.day<=? AND trim(o.mood)<>'')",
        (uid, day, uid, day, uid, day),
    ).fetchone()[0]
    return [
        count("运动|跑|散步|走路|步行|训练|步数|健身|游泳|骑行|跳绳|瑜伽"),
        moods + count("心情|情绪"), count("喝水|饮水|补水"), count("睡|早寝|作息"),
        1 + len(done),
    ]


def _sky(text: str) -> str | None:
    for pattern, sky in (
        ("惊喜|幸福|特别开心|感动|彩虹", "彩虹"), ("不开心|难过|低落|伤心|沮丧|委屈", "雨"),
        ("烦|生气|焦虑|紧张|愤怒", "风"), ("迷茫|困惑|疲惫|累|迷糊", "雾"),
        ("开心|高兴|快乐|放松|专注|愉快", "晴"), ("平静|一般|平淡|普通", "多云"),
    ):
        if re.search(pattern, text):
            return sky
    return None


def _summaries(conn, uid, day, until):
    # 岛上旁观只使用主动分享给 watch 的当日独立摘要。每次重新检查撤销与生效时间。
    return conn.execute(
        "SELECT s.body,s.scope,time(a.granted_at,'+8 hours') AS granted "
        "FROM shared_summaries s JOIN authorizations a ON s.id=a.summary_id "
        "AND s.user_id=a.user_id AND s.scope=a.scope "
        "WHERE s.user_id=? AND a.audience='watch' AND a.status='active' AND s.revoked=0 "
        "AND date(s.created_at,'+8 hours')=? AND date(a.granted_at,'+8 hours')=? "
        "AND time(a.granted_at,'+8 hours')<=? ORDER BY a.granted_at DESC",
        (uid, day, day, until),
    ).fetchall()


def _weather(conn, uid, day, summaries):
    mood = conn.execute(
        "SELECT j.feelings FROM journal_entries j LEFT JOIN island_mood_edits e ON e.entry_id=j.id "
        "WHERE j.user_id=? AND j.day=? AND trim(j.feelings)<>'' AND (j.mode_used='manual' OR e.entry_id IS NOT NULL) ORDER BY j.rowid DESC LIMIT 1",
        (uid, day),
    ).fetchone() or conn.execute(
        "SELECT o.mood FROM onboarding_profiles o JOIN diaries d "
        "ON d.id=o.draft_diary_id AND d.user_id=o.user_id WHERE o.user_id=? AND d.day=?",
        (uid, day),
    ).fetchone()
    if mood and (mood[0] or "").strip():
        return _sky(mood[0]) or "多云", "本人填写的心情"
    for row in summaries:
        if row["scope"] == "psychological" and (sky := _sky(row["body"])):
            return sky, "已授权的旁观摘要推测"
    records = conn.execute(
        "SELECT metric_key,value FROM wearable_records WHERE user_id=? AND day=? "
        "AND source='wearable' AND lower(trim(authorization_scope)) IN ('island','watch','companion_reference') "
        "AND metric_key IN ('mood','stress','vitality','stress_index','emotion_tag','vitality_score') ORDER BY created_at DESC", (uid, day),
    )
    for record in records:
        value = json.loads(record["value"] or "null")
        if isinstance(value, str) and (sky := _sky(value)):
            return sky, "已授权的穿戴记录"
        if isinstance(value, (float, int)) and 0 <= value <= 100:
            score = 100 - value if record["metric_key"] in ("stress","stress_index") else value
            return ("晴" if score >= 70 else "雾" if score < 35 else "多云"), "已授权的穿戴记录"
    return "多云", "小岛默认天气"



def _project(plan, pair, day, until, summaries):
    locations = plan["homes"].copy()
    notes = {actor: [] for actor in locations}
    events = []
    for action in plan["actions"]:
        action = dict(action)
        when = action["time"]
        if when > until[:5]:
            break
        actors, region = action["actors"], action["region"]
        for actor in actors:
            locations[actor] = region
        action["positions"] = locations.copy()
        if len(actors) == 1:
            actor = actors[0]
            title = "回到小屋" if when >= "21:00" else "出门散步"
            notes[actor].append(f"{when}，我在{PLACES[region]}附近{title}。")
            if when >= "21:00" and actor in plan.get("notes", {}):
                notes[actor].append(plan["notes"][actor])
            if actor in pair:
                events.append({**action, "id": f"{day}-{when}-{actor}", "title": title,
                               "category": "岛上生活", "lines": []})
            continue
        # 只有两位搭子可以聊到主人。白名单只传达主题，不复述摘要、指标或姓名。
        if when == "20:35" and actors == pair:
            topics = (("散步|跑步|运动", "运动"), ("休息|睡眠", "休息"), ("阅读|读书", "读书"))
            topic = next((label for row in summaries if row["granted"] <= when + ":00"
                          for pattern, label in topics if re.search(pattern, row["body"])), None)
            if topic:
                action = {**action, "category": "关于我", "lines": action["lines"] + [
                    {"actor": actors[0], "text": f"岛主今天分享了和{topic}有关的事。"},
                    {"actor": actors[1], "text": "咱们给岛主留一张小卡片，写上「按自己的节奏来」。"},
                ]}
        events.append(action)
        action["entries"] = {}
        for actor in actors:
            other = actors[1] if actor == actors[0] else actors[0]
            friend = plan.get("names", {}).get(other) or (animals.animal_by_id(other) or {}).get("name_cn", "新朋友")
            notes[actor].append(f"{when}，在{PLACES[region]}遇见了{friend}。{action['lines'][-1]['text']}")
            if action.get("category") != "关于我":
                action["entries"][actor] = notes[actor][-1]
    diaries = {actor: "\n".join(entries) for actor, entries in notes.items() if entries}
    return events, locations, diaries


@router.get("/island")
def snapshot(date_text: str | None = Query(None, alias="date"), user: dict = Depends(current_user)):
    now = clock.local_now(ZONE)
    day = now.date().isoformat() if date_text is None else date_text
    try:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError
    except ValueError:
        fail(400, "invalid_date", "日期格式应为 YYYY-MM-DD")
    if day > now.date().isoformat():
        fail(400, "future_date", "还不能查看未来的小岛")
    until = now.strftime("%H:%M:%S") if day == now.date().isoformat() else "23:59:59"
    uid = user["user_id"]
    with store.db() as conn:
        conn.execute("BEGIN")
        row = conn.execute(
            "SELECT plan,pair FROM island_days WHERE user_id=? AND day=?", (uid, day),
        ).fetchone()
        summaries = _summaries(conn, uid, day, until)
        sky, source = _weather(conn, uid, day, summaries)
        growth = _growth(conn, uid, day)
        prior = _growth(conn, uid, (date.fromisoformat(day) - timedelta(days=1)).isoformat()) if day > "0001-01-01" else growth
        # Distinct active days, not app opens. No artificial progress from an idle scheduler.
        used = conn.execute(
            "SELECT COUNT(DISTINCT day) FROM journal_entries WHERE user_id=? AND day<=?",
            (uid,day)).fetchone()[0]
        growth[4] += used
        past = conn.execute(
            "SELECT day,plan FROM island_days WHERE user_id=? AND day<? ORDER BY day DESC LIMIT 14",
            (uid, day),
        ).fetchall()
    previous = []
    for item in past:
        for v in reversed(json.loads(item["plan"])["actions"]):
            if len(v["actors"]) == 2:
                previous.append({"day": item["day"], "actors": v["actors"], "title": v["title"],
                                 "time": v["time"], "region": v["region"]})
    celebrations = [msg for i, msg in enumerate(("晴芽原野开出了向日葵", "松果森林冒出了小蘑菇",
                      "泡泡水湾的荷花开了", "星眠山谷点亮了新星")) if growth[i] > prior[i]]
    if row:
        plan = json.loads(row["plan"])
        pair = json.loads(row["pair"])
        events, locations, diaries = _project(plan, pair, day, until, summaries)
    else:
        events, diaries = [], {}
        locations = {key: animals.REGION_KEYS.index(card["region"]) for key, card in animals.BY_ID.items()}
    return {"date": day, "weather": sky, "weatherSource": source, "growth": growth,
            "events": events, "locations": locations, "diaries": diaries,
            "pair": pair if row else [], "names": plan.get("names", {}) if row else {},
            "memories": previous, "celebrations": celebrations}
