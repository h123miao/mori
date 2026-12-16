"""Round 8 / R9-09: one watch interaction forms one AI diary PER companion.

The two diaries must be role-attributed, independent, and carry no user raw
text or authorized health facts (basis stays fictional).
"""
from app.generation import generate_turn
from app.models import ChatMode, Topic

from tests.conftest import make_turn


def test_watch_forms_two_independent_role_diaries():
    r = generate_turn(make_turn(
        ChatMode.watch, topic=Topic.wellbeing,
        text="不该进入 diary 的私聊原文",
        summary="用户授权的睡眠摘要：3 小时",
    ))
    ai = [d for d in r.diary_suggestions if d.kind.value == "ai"]
    assert len(ai) == 2, "一轮旁观互动应为两位搭子各生成一条 AI 虚构日记"
    assert {d.role.value for d in ai} == {"physical", "psychological"}

    # Independent, role-specific titles/bodies — not a single shared summary.
    phys = next(d for d in ai if d.role.value == "physical")
    psych = next(d for d in ai if d.role.value == "psychological")
    assert phys.title != psych.title
    assert phys.body != psych.body
    assert phys.title.startswith("阿衡") or "阿衡" in phys.title
    assert "小栖" in psych.title

    # No user raw text / health facts leak into role fiction.
    for d in ai:
        assert "不该进入 diary 的私聊原文" not in d.body
        assert "3 小时" not in d.body
        assert "虚构" in d.body
