"""每日成长日记：角色基础素材驱动 + 自由创作 + 护栏。

本轮改造：去掉固定主题池、固定地点、五段成长阶段等「模板」注入，
只提供静态角色基础素材（物种/性格/身份/习性/道具/外形），今日主题与情节由模型自由创作。
保留的护栏：隐私隔离、接续前文、JSON 结构、地区植物逻辑、不照搬影视原作。
"""

from __future__ import annotations

from app import generation
from app.models import (
    LifeDiaryItem,
    LifeDiaryRequest,
    ProviderConfig,
    ProviderId,
    Role,
)
from app.roles import animal_city_seed


class FakeLiveProvider:
    """Capture the prompt and return a structured model payload."""

    name = "fake-live"
    is_mock = False

    def __init__(self) -> None:
        self.tasks = []

    def generate(self, task, config):
        self.tasks.append(task)
        return {
            "title": "在旧路标旁重新认路",
            "summary": "阿衡在岛上把一张旧路线图补上了新的路标。",
            "text": (
                "今天风从坡道尽头吹下来，阿衡在旧路标旁停了很久。昨天他把自己绕晕了，"
                "今天决定不再假装熟悉每条岔路。他向送货员问了一条更慢但更稳的路，"
                "顺手把模糊的箭头重新画了一遍。傍晚收工时，他第一次觉得这座岛没有那么吵。"
            ),
        }


def _live_request(**overrides):
    data = dict(
        role=Role.physical,
        name="阿衡",
        age=24,
        day="2026-12-17",
        day_index=7,
        previous_diaries=[
            LifeDiaryItem(day="2026-12-16", summary="在坡道替送货员带了一段路。")
        ],
        provider_config=ProviderConfig(provider_id=ProviderId.deepseek, model="deepseek-test"),
    )
    data.update(overrides)
    return LifeDiaryRequest(**data)


def test_seed_no_longer_injects_fixed_daily_template():
    """主题/地点/关键词不再是按天取模的固定池，arc 也不再分五段。"""
    first = animal_city_seed(Role.physical, "阿衡", 0, 24, [])
    second = animal_city_seed(Role.physical, "阿衡", 1, 24, [])
    assert first["city"] == "青榕城"
    assert first["species"] == "岩羊"
    assert "自由创作" in first["theme"] or "小事" in first["theme"]
    # arc 只是中性天数锚点，不再出现旧的五段阶段词
    for old_stage in ("抵达与陌生", "摸索与碰壁", "误解与试探", "同行与担当", "回望与引路"):
        assert old_stage not in first["arc"]
    # 基础素材始终随种子提供
    assert isinstance(first["basics"], str) and first["species"] in first["basics"]


def test_live_prompt_has_basics_but_no_fixed_theme(monkeypatch):
    fake = FakeLiveProvider()
    monkeypatch.setattr(generation, "select_provider", lambda config: fake)

    result = generation.generate_life_diary(_live_request())

    assert result.source == "model"
    assert result.mode_used == "live"
    assert "按年龄摘要" not in result.text
    assert len(fake.tasks) == 1
    task = fake.tasks[0]
    prompt = task.system_prompt + "\n" + task.user_prompt
    assert task.task_type == "life_diary"
    # 角色基础素材进入提示词
    assert "角色基础设定" in prompt
    assert "岩羊" in prompt
    # 护栏仍在
    assert "森屿岛" in prompt
    assert "严禁照搬" in prompt
    assert "Zootopia" in prompt
    assert "前几天记录" in prompt
    assert "day_index=7" in prompt
    # 关键：不再注入固定每日主题/五段成长阶段
    assert "今日主题：" not in prompt
    for old_stage in ("误解与试探", "同行与担当", "回望与引路"):
        assert old_stage not in prompt
    assert "自行决定" in prompt


def test_mock_fallback_is_neutral_template():
    request = LifeDiaryRequest(
        role=Role.psychological,
        name="小栖",
        age=21,
        day="2026-12-17",
        day_index=0,
    )
    result = generation.generate_life_diary(request)
    assert result.source == "template"
    assert result.mode_used == "mock"
    assert "夜枭" in result.text
    assert "按年龄摘要" not in result.text
    # 中性兜底不再声明固定主题或家乡细节
    assert "旧书镇" not in result.text
    assert "一件小事" in result.title


def test_selected_animal_and_island_signals_enter_prompt(monkeypatch):
    fake = FakeLiveProvider()
    monkeypatch.setattr(generation, "select_provider", lambda config: fake)

    request = _live_request(
        role=Role.psychological,
        role_label="心理搭子",
        name="阿策",
        age=1,
        day_index=0,
        animal={
            "id": "13",
            "name_cn": "斑斑",
            "name_en": "Dapple",
            "species": "小鹿",
            "personality": "优雅内敛的森系文青",
            "identity": "林学系园艺社长",
            "traits": "对植物和气味极敏感",
            "props": "复古邮差包、植物标本夹",
            "appearance": "浅栗色毛皮点缀白色梅花斑",
            "region": "松果森林",
            "region_key": "pine",
            "region_function": "情绪与治愈",
        },
        island_signals={"mood_recorded": True, "exercise_done": False},
    )
    result = generation.generate_life_diary(request)
    assert result.source == "model"
    prompt = fake.tasks[0].system_prompt + "\n" + fake.tasks[0].user_prompt
    # 新设定（13 小鹿）的基础素材进入提示词
    assert "小鹿" in prompt
    assert "Dapple" in prompt
    assert "林学系园艺社长" in prompt
    assert "植物标本夹" in prompt
    assert "森屿岛" in prompt
    assert "松果森林" in prompt
    assert "mood_recorded" in prompt
    assert "蘑菇" in prompt
    assert "Zootopia" in prompt


def test_custom_animal_basics_enter_prompt(monkeypatch):
    """完全自定义角色（非预设）的基础设定同样进入提示词。"""
    fake = FakeLiveProvider()
    monkeypatch.setattr(generation, "select_provider", lambda config: fake)
    request = _live_request(
        name="星尘",
        age=3,
        animal={
            "id": "C-custom",
            "custom": True,
            "name_cn": "星尘",
            "name_en": "Stardust",
            "species": "会发光的云朵鲸",
            "personality": "安静又爱做梦",
            "identity": "星图绘制师",
            "traits": "靠发光触须感知风向",
            "props": "装着星屑的玻璃瓶",
            "region": "星眠山谷",
            "region_key": "starry",
            "region_function": "睡眠与陪伴",
        },
    )
    result = generation.generate_life_diary(request)
    assert result.source == "model"
    prompt = fake.tasks[0].system_prompt + "\n" + fake.tasks[0].user_prompt
    assert "会发光的云朵鲸" in prompt
    assert "星图绘制师" in prompt
    assert "装着星屑的玻璃瓶" in prompt
