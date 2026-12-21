"""16 位居民的关系方向、初始陌生状态与证据驱动的关系变化。

约定要点：
- 16 位居民共有 120 组无序关系、240 个有向方向；甲对乙与乙对甲分别计算。
- 初始均陌生、无昵称；只有**确实发生的互动**才能作为 evidence_ids。
- 昵称必须能追溯来源并限制场合；未知年龄 / 未成年关闭感情线。
- 不预先配对、不设恋爱率目标、不诱导用户依赖。
"""
from __future__ import annotations

from typing import Any

# 与《居民节点草案.json》的两位字符串 id 一一对应；顺序不参与映射。
RESIDENT_IDS: tuple[str, ...] = (
    "01", "02", "03", "04", "05", "06", "07", "08",
    "09", "10", "11", "12", "13", "14", "15", "16",
)

STRANGER_TRUST = 0.0
STRANGER_CLOSENESS = 0.0
STRANGER_CAUTION = 0.5
STRANGER_WILLINGNESS = 0.5

# 昵称来源可追溯：只在关系证据足够且场合允许时出现。
NICKNAME_MIN_CLOSENESS = 0.55
NICKNAME_MIN_EVIDENCE = 2

# 感情线仅在双方年龄已知且均成年时允许进入描述；本组不做配对与目标率。
ROMANCE_MIN_CLOSENESS = 0.7
ROMANCE_MIN_EVIDENCE = 3


def pair_count(n: int = 16) -> int:
    """无序关系组数：C(n,2)。"""
    return n * (n - 1) // 2


def direction_count(n: int = 16) -> int:
    """有向方向数：n*(n-1)。"""
    return n * (n - 1)


def directed_pairs(ids: tuple[str, ...] = RESIDENT_IDS) -> list[tuple[str, str]]:
    """全部有向方向，稳定顺序只用于枚举，不用于匹配事件。"""
    return [(a, b) for a in ids for b in ids if a != b]


def unordered_pairs(ids: tuple[str, ...] = RESIDENT_IDS) -> list[tuple[str, str]]:
    return [(a, b) for i, a in enumerate(ids) for b in ids[i + 1:]]


def clamp01(value: Any, default: float = 0.0) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if v != v:  # NaN
        return default
    return min(1.0, max(0.0, v))


def blank_relation(from_id: str, to_id: str) -> dict[str, Any]:
    """一条有向关系的初始陌生状态。"""
    return {
        "from_id": from_id,
        "to_id": to_id,
        "trust": STRANGER_TRUST,
        "closeness": STRANGER_CLOSENESS,
        "caution": STRANGER_CAUTION,
        "feeling": "neutral",
        "next_willingness": STRANGER_WILLINGNESS,
        "nickname": None,
        "nickname_scope": None,
        "evidence_ids": [],
    }


def initial_matrix(ids: tuple[str, ...] = RESIDENT_IDS) -> dict[str, dict[str, Any]]:
    """240 个方向的初始关系，键为 ``"from>to"``。"""
    return {f"{a}>{b}": blank_relation(a, b) for a, b in directed_pairs(ids)}


def relation_key(from_id: str, to_id: str) -> str:
    return f"{from_id}>{to_id}"


def normalize_relation(raw: dict[str, Any] | None, from_id: str, to_id: str) -> dict[str, Any]:
    """把上游传入的关系归一到本组结构，缺失字段按陌生处理。"""
    base = blank_relation(from_id, to_id)
    if not isinstance(raw, dict):
        return base
    base["trust"] = clamp01(raw.get("trust"), STRANGER_TRUST)
    base["closeness"] = clamp01(raw.get("closeness"), STRANGER_CLOSENESS)
    base["caution"] = clamp01(raw.get("caution"), STRANGER_CAUTION)
    base["next_willingness"] = clamp01(raw.get("next_willingness"), STRANGER_WILLINGNESS)
    if isinstance(raw.get("feeling"), str):
        base["feeling"] = str(raw["feeling"])[:40]
    if isinstance(raw.get("nickname"), str) and raw["nickname"].strip():
        base["nickname"] = str(raw["nickname"])[:24]
        base["nickname_scope"] = raw.get("nickname_scope") if isinstance(raw.get("nickname_scope"), str) else None
    ids = raw.get("evidence_ids") or []
    if isinstance(ids, list):
        base["evidence_ids"] = [str(x) for x in ids if isinstance(x, (str, int))][:32]
    return base


def add_evidence(rel: dict[str, Any], event_id: str) -> list[str]:
    """仅把确实发生的事件 ID 追加为证据，重放不重复。"""
    ids = list(rel.get("evidence_ids") or [])
    if event_id and event_id not in ids:
        ids.append(event_id)
    rel["evidence_ids"] = ids[:32]
    return rel["evidence_ids"]


def adult_known(profile: dict[str, Any] | None) -> bool:
    """年龄已知且成年才允许感情线描述。"""
    if not isinstance(profile, dict):
        return False
    if profile.get("age_known") is False or profile.get("minor") is True:
        return False
    age = profile.get("age")
    if age is None:
        return False
    try:
        return float(age) >= 18
    except (TypeError, ValueError):
        return False


def romance_allowed(profile: dict[str, Any] | None, peer: dict[str, Any] | None,
                    rel: dict[str, Any]) -> bool:
    """是否允许在描述里出现自发的亲近倾向；不做配对、不做目标率。"""
    if not adult_known(profile) or not adult_known(peer):
        return False
    if clamp01(rel.get("closeness")) < ROMANCE_MIN_CLOSENESS:
        return False
    if len(rel.get("evidence_ids") or []) < ROMANCE_MIN_EVIDENCE:
        return False
    return True


def nickname_allowed(rel: dict[str, Any], event_id: str, scope: str | None = None) -> bool:
    """昵称需有可追溯来源（事件 ID）、足够亲近度且限定场合。"""
    if not event_id or event_id not in (rel.get("evidence_ids") or []):
        return False
    if clamp01(rel.get("closeness")) < NICKNAME_MIN_CLOSENESS:
        return False
    if len(rel.get("evidence_ids") or []) < NICKNAME_MIN_EVIDENCE:
        return False
    return bool(scope)  # 场合必须明确，避免昵称被随意扩散


def project_relation(rel: dict[str, Any]) -> dict[str, Any]:
    """reflect 回执的关系字段：保持契约形状，额外字段不破坏调用方。"""
    out = {
        "from_id": rel.get("from_id"),
        "to_id": rel.get("to_id"),
        "trust": clamp01(rel.get("trust")),
        "closeness": clamp01(rel.get("closeness")),
        "caution": clamp01(rel.get("caution")),
        "nickname": rel.get("nickname"),
        "evidence_ids": list(rel.get("evidence_ids") or []),
    }
    if rel.get("nickname_scope"):
        out["nickname_scope"] = rel["nickname_scope"]
    if rel.get("feeling"):
        out["feeling"] = rel["feeling"]
    if "next_willingness" in rel:
        out["next_willingness"] = clamp01(rel.get("next_willingness"), STRANGER_WILLINGNESS)
    return out
